"""Read the text of a picture using the Windows OCR engine in a reusable worker."""

import base64
import json
import math
import os
from pathlib import Path
import subprocess
from threading import Lock, Timer


_COMMAND = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$ocrType = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$resultType = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$decoderType = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$imageType = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
[Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapAlphaMode, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
$engine = $ocrType::TryCreateFromUserProfileLanguages()
if (!$engine) {
    foreach ($language in $ocrType::AvailableRecognizerLanguages) {
        $engine = $ocrType::TryCreateFromLanguage($language)
        if ($engine) { break }
    }
}
if (!$engine) { throw 'No Windows OCR language is installed.' }
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation'+[char]96+'1'
} | Select-Object -First 1
function Receive($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}
while ($line = [Console]::ReadLine()) {
    $stream = $null
    $randomAccess = $null
    $image = $null
    try {
        $stream = [IO.MemoryStream]::new([Convert]::FromBase64String($line))
        $randomAccess = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream)
        $decoder = Receive ($decoderType::CreateAsync($randomAccess)) $decoderType
        $image = Receive ($decoder.GetSoftwareBitmapAsync(
            [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
            [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore)) $imageType
        $result = Receive ($engine.RecognizeAsync($image)) $resultType
        # Every line with its box: text, left, top, width, height in image pixels, and its words' boxes. The
        # boxes stand in the picture as the engine turned it by TextAngle (upright_lines turns them back).
        $rows = [Collections.Generic.List[object]]::new()
        foreach ($found in $result.Lines) {
            $left = $top = [double]::MaxValue
            $right = $bottom = 0
            $words = [Collections.Generic.List[object]]::new()
            foreach ($word in $found.Words) {
                $box = $word.BoundingRect
                $left = [Math]::Min($left, $box.X)
                $top = [Math]::Min($top, $box.Y)
                $right = [Math]::Max($right, $box.Right)
                $bottom = [Math]::Max($bottom, $box.Bottom)
                $words.Add(@([int]$box.X, [int]$box.Y, [int]$box.Width, [int]$box.Height))
            }
            if ($right -gt $left) {
                $high = [int]($bottom - $top)
                $rows.Add(@($found.Text, [int]$left, [int]$top, [int]($right - $left), $high, $words))
            }
        }
        $output = @{lines = $rows; angle = $result.TextAngle; size = @($image.PixelWidth, $image.PixelHeight)}
    } catch {
        $output = @{error = $_.Exception.Message}
    } finally {
        if ($image) { $image.Dispose() }
        if ($randomAccess) { $randomAccess.Dispose() }
        if ($stream) { $stream.Dispose() }
    }
    [Console]::WriteLine((ConvertTo-Json -InputObject $output -Compress -Depth 6))
}
"""


# How long one request may take before the worker is stopped (seconds). The first of a new worker waits longer: it
# starts PowerShell and loads Windows' text recognition, a few seconds on a slow PC. With five seconds there it was
# stopped before its first answer, and so at every press of the Runeshape key (19.12.2026, users in the chat: "Alt+R
# does nothing").
TIMEOUT = 5
FIRST_TIMEOUT = 20

# Windows' text recognition guesses how far the text is turned (OcrResult.TextAngle) and gives its boxes in the picture
# turned upright by that angle, about the picture's centre. Over the game it guesses wrong: the game's own writing never
# leans, but foliage and the scene's lines made it read the frames of Fabi's video of 20.12.2026, 15:46, at anything
# from -9.2° to +7° (and -26°, with no line read), from one frame to the next. The book's row "1x Farrul's Rune of the
# Chase" stood still; its box moved with the angle, from a frame at +5.5° to one at -9.2° 136 px right and 225 px up
# (screen pixels), three times as high: the Runeshape book's column jumped about. upright_lines turns the boxes back.
# A word's box in the turned picture holds the word turned by the angle, its width and height mixed; undone, at least
# UPRIGHT_SHARES of the box's width and height remain (a short word, the OCR's noise).
UPRIGHT_SHARES = (.5, .25)


def upright_lines(lines, angle=None, size=None):
    """((text, left, top, width, height), ...) of the OCR's `lines` ([text, left, top, width, height, word boxes],
    the word boxes optional), upright in the picture of `size` (width, height): each word's box turned back by the
    engine's `angle` (degrees, None or 0 for none) about the picture's centre, its width and height freed of the turn,
    the line's box around its words."""
    if not angle or not size:
        return tuple((str(text), int(left), int(top), int(width), int(height))
                     for text, left, top, width, height, *_ in lines)
    turn = math.radians(float(angle))
    cos, sin = math.cos(turn), math.sin(turn)
    lean, mixed = abs(sin), cos * cos - sin * sin
    centre_x, centre_y = size[0] / 2, size[1] / 2
    found = []
    for text, left, top, width, height, *words in lines:
        boxes = []
        for x, y, word_width, word_height in (words[0] if words and words[0] else ((left, top, width, height),)):
            across, down = x + word_width / 2 - centre_x, y + word_height / 2 - centre_y
            middle_x, middle_y = centre_x + across * cos - down * sin, centre_y + across * sin + down * cos
            wide = max((word_width * cos - word_height * lean) / mixed, word_width * UPRIGHT_SHARES[0])
            high = max((word_height * cos - word_width * lean) / mixed, word_height * UPRIGHT_SHARES[1])
            boxes.append((middle_x - wide / 2, middle_y - high / 2, middle_x + wide / 2, middle_y + high / 2))
        line_left, line_top = min(box[0] for box in boxes), min(box[1] for box in boxes)
        line_right, line_bottom = max(box[2] for box in boxes), max(box[3] for box in boxes)
        found.append((str(text), round(line_left), round(line_top), round(line_right - line_left),
                      round(line_bottom - line_top)))
    return tuple(found)


class WindowsPanelOCR:
    def __init__(self):
        self.process = None
        self.fresh = False  # the worker has not answered yet
        self.closed = False
        self.lock = Lock()
        # One request at a time: each answer is the line the worker writes after its request.
        self.exchange = Lock()

    def read_lines(self, bitmap):
        """Every line of text in the image with its box: ((text, left, top, width, height), ...) in pixels, upright
        in the image whatever angle the engine read the text at (upright_lines)."""
        result = self._request(bitmap)
        return upright_lines(result.get("lines") or (), result.get("angle"), result.get("size"))

    def _request(self, bitmap):
        with self.exchange:
            return self._exchange(bitmap)

    def _exchange(self, bitmap):
        with self.lock:
            if self.closed:
                return {"lines": []}
            if self.process is None or self.process.poll() is not None:
                if self.process is not None:
                    self.process.stdin.close()
                    self.process.stdout.close()
                executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
                command = base64.b64encode(_COMMAND.encode("utf-16-le")).decode("ascii")
                self.process = subprocess.Popen(
                    [str(executable), "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW,
                )
                self.fresh = True
            process = self.process
        timeout = Timer(FIRST_TIMEOUT if self.fresh else TIMEOUT, process.kill)
        timeout.daemon = True
        timeout.start()
        try:
            encoded = base64.b64encode(bitmap).decode("ascii")
            process.stdin.write(f"{encoded}\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except (BrokenPipeError, ValueError) as error:
            raise OSError("Windows OCR worker stopped") from error
        finally:
            timeout.cancel()
        if not line:
            raise OSError("Windows OCR worker returned no result")
        self.fresh = False
        result = json.loads(line)
        if "error" in result:
            raise OSError(result["error"])
        return result

    def close(self):
        with self.lock:
            self.closed = True
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
        # A thread still waiting for its answer gets none now. Python crashed while closing when that thread held the
        # pipe (Fabi's Runbook, 26.12.2026, 15:02).
        if self.exchange.acquire(timeout=2):
            self.exchange.release()
