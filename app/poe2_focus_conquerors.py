"""Focus steps for Varric's optional battles in Acts 1–4 (game client 1.0.0.1)."""
from poe2_focus_steps import step


RETURN_TO_CLEARFELL_CAMP = step(
    "Kehre ins Lichtfall-Lager zurück.", "Kehre ins Clearfell Encampment zurück.",
    "Return to Clearfell Encampment.", to="Clearfell Encampment",
)
RETURN_TO_CARAVAN = step(
    "Kehre zur Ardura-Karawane zurück.", "Kehre zur Ardura Caravan zurück.",
    "Return to the Ardura Caravan.", to="The Ardura Caravan",
)
RETURN_TO_ZIGGURAT = step(
    "Kehre ins Zikkurat-Lager zurück.", "Kehre ins Ziggurat Encampment zurück.",
    "Return to Ziggurat Encampment.", to="Ziggurat Encampment",
)
RETURN_TO_KINGSMARCH = step(
    "Kehre nach Königsmark zurück.", "Kehre nach Kingsmarch zurück.",
    "Return to Kingsmarch.", to="Kingsmarch",
)


CONQUEROR_STEPS = {
    "forest outpost": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Tormund, Offizier der Vorhut.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Tormund, Vanguard Officer.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Tormund, Vanguard Officer.",
            check="route:a1-forest-outpost",
        ),
        step(
            "Sprich danach mit Varric. Heb den Außenpostenschlüssel auf und plündere damit die Schatzkammer. Sammle Nachschub, dann schickt dich Varric zum Verderbten Weiler.",
            "Sprich danach mit Varric. Heb den Outpost Key auf und plündere damit die Schatzkammer. Sammle Supplies, dann schickt dich Varric zum Corrupted Hamlet.",
            "Then speak to Varric. Pick up the Outpost Key and use it to loot the Treasury. Gather Supplies, then Varric sends you to the Corrupted Hamlet.",
            check="run:a1-forest-outpost-varric",
        ),
        RETURN_TO_CLEARFELL_CAMP,
    ),
    "corrupted hamlet": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Bortol, Anführer der Plünderer.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Bortol, Raider Captain.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Bortol, Raider Captain.",
            check="route:a1-corrupted-hamlet",
        ),
        step(
            "Sprich danach mit Varric. Heb den Stallschlüssel auf und plündere damit die Schatzkammer. Sammle Nachschub, dann schickt dich Varric zum Bedrohten Dorf.",
            "Sprich danach mit Varric. Heb den Hutch Key auf und plündere damit die Schatzkammer. Sammle Supplies, dann schickt dich Varric zum Threatened Village.",
            "Then speak to Varric. Pick up the Hutch Key and use it to loot the Treasury. Gather Supplies, then Varric sends you to the Threatened Village.",
            check="run:a1-corrupted-hamlet-varric",
        ),
        RETURN_TO_CLEARFELL_CAMP,
    ),
    "threatened village": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen.",
            "Make your battle preparations. Defeat the enemy troops.",
            check="route:a1-threatened-village",
        ),
        step(
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Nachschub, dann schickt dich Varric zum Gefängnis von Ogham.",
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Supplies, dann schickt dich Varric zum Ogham Prison.",
            "Then speak to Varric. Loot the reward chests. Gather Supplies, then Varric sends you to Ogham Prison.",
            check="run:a1-threatened-village-varric",
        ),
        RETURN_TO_CLEARFELL_CAMP,
    ),
    "ogham prison": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Moricar, den Höllenwächter.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Moricar, the Fell Warden.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Moricar, the Fell Warden.",
            check="route:a1-ogham-prison",
        ),
        step(
            "Sprich danach mit Varric. Heb den Schatzkammerschlüssel auf und plündere damit die Schatzkammer. Als Belohnung von Varric wählst du Sanguarharz oder Sanguarfaden.",
            "Sprich danach mit Varric. Heb den Treasury Key auf und plündere damit die Schatzkammer. Als Belohnung von Varric wählst du Sanguar Resin oder Sanguar Thread.",
            "Then speak to Varric. Pick up the Treasury Key and use it to loot the Treasury. For Varric's reward, choose Sanguar Resin or Sanguar Thread.",
            check="run:a1-ogham-prison-varric",
        ),
        RETURN_TO_CLEARFELL_CAMP,
    ),
    "crimson cemetery": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihre Kommandanten Stenor, Bote der Abenddämmerung und Trivian, Rufer der Morgendämmerung.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihre Kommandanten Stenor, the Dusk Bringer und Trivian, the Dawn Caller.",
            "Make your battle preparations. Defeat the enemy troops and their commanders, Stenor, the Dusk Bringer and Trivian, the Dawn Caller.",
            check="route:a1-crimson-cemetery",
        ),
        step(
            "Sprich danach mit Varric. Heb den Gruftschlüssel auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Crypt Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Crypt Key and use it to loot the Treasury.",
            check="run:a1-crimson-cemetery-varric",
        ),
        RETURN_TO_CLEARFELL_CAMP,
    ),
    "bandit caravan": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Drakkan, Faridun-Dekhari.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Drakkan, Faridun Dekhari.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Drakkan, Faridun Dekhari.",
            check="route:a2-bandit-caravan",
        ),
        step(
            "Sprich danach mit Varric. Heb den Banditenschlüssel auf und plündere damit die Schatzkammer. Sammle Nachschub, dann schickt dich Varric zum Befestigten Tor.",
            "Sprich danach mit Varric. Heb den Bandit Key auf und plündere damit die Schatzkammer. Sammle Supplies, dann schickt dich Varric zum Fortified Gate.",
            "Then speak to Varric. Pick up the Bandit Key and use it to loot the Treasury. Gather Supplies, then Varric sends you to the Fortified Gate.",
            check="run:a2-bandit-caravan-varric",
        ),
        RETURN_TO_CARAVAN,
    ),
    "fortified gate": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Vornas, die Höllenflamme.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Vornas, the Fell Flame.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Vornas, the Fell Flame.",
            check="route:a2-fortified-gate",
        ),
        step(
            "Sprich danach mit Varric. Heb den Torschlüssel auf und plündere damit die Schatzkammer. Sammle Nachschub, dann schickt dich Varric zum Heiligen Tempel.",
            "Sprich danach mit Varric. Heb den Gate Key auf und plündere damit die Schatzkammer. Sammle Supplies, dann schickt dich Varric zum Sacred Temple.",
            "Then speak to Varric. Pick up the Gate Key and use it to loot the Treasury. Gather Supplies, then Varric sends you to the Sacred Temple.",
            check="run:a2-fortified-gate-varric",
        ),
        RETURN_TO_CARAVAN,
    ),
    "sacred temple": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten.",
            "Make your battle preparations. Defeat the enemy troops and their commander.",
            check="route:a2-sacred-temple",
        ),
        step(
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Nachschub, dann schickt dich Varric zum Ausgetrockneten Reservoir.",
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Supplies, dann schickt dich Varric zum Arid Reservoir.",
            "Then speak to Varric. Loot the reward chests. Gather Supplies, then Varric sends you to the Arid Reservoir.",
            check="run:a2-sacred-temple-varric",
        ),
        RETURN_TO_CARAVAN,
    ),
    "arid reservoir": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Azmadi, den Faridunprinz.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Azmadi, the Faridun Prince.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Azmadi, the Faridun Prince.",
            check="route:a2-arid-reservoir",
        ),
        step(
            "Sprich danach mit Varric. Heb den Reservoirschlüssel auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Reservoir Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Reservoir Key and use it to loot the Treasury.",
            check="run:a2-arid-reservoir-varric",
        ),
        RETURN_TO_CARAVAN,
    ),
    "serpent clan stronghold": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Elzarah, den Kobrafürsten.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Elzarah, the Cobra Lord.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Elzarah, the Cobra Lord.",
            check="route:a2-serpent-stronghold",
        ),
        step(
            "Sprich danach mit Varric. Heb den Schlangenschlüssel auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Serpent Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Serpent Key and use it to loot the Treasury.",
            check="run:a2-serpent-stronghold-varric",
        ),
        RETURN_TO_CARAVAN,
    ),
    "imperilled encampment": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen.",
            "Make your battle preparations. Defeat the enemy troops.",
            check="route:a3-imperilled-encampment",
        ),
        step(
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Nachschub, dann schickt dich Varric zum Azak-Dorf.",
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Supplies, dann schickt dich Varric zum Azak Village.",
            "Then speak to Varric. Loot the reward chests. Gather Supplies, then Varric sends you to Azak Village.",
            check="run:a3-imperilled-encampment-varric",
        ),
        RETURN_TO_ZIGGURAT,
    ),
    "azak village": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihre Kommandanten Ixlitzi, die Bluttrinkerin und Jikatzi, den Fleischreißer.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihre Kommandanten Ixlitzi, the Blood Drinker und Jikatzi, the Flesh Tearer.",
            "Make your battle preparations. Defeat the enemy troops and their commanders, Ixlitzi, the Blood Drinker and Jikatzi, the Flesh Tearer.",
            check="route:a3-azak-village",
        ),
        step(
            "Sprich danach mit Varric. Heb den Azak-Schlüssel auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Azak Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Azak Key and use it to loot the Treasury.",
            check="run:a3-azak-village-varric",
        ),
        RETURN_TO_ZIGGURAT,
    ),
    "menacing ritual site": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Rakkar, die Gefrorene Klaue.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Rakkar, the Frozen Talon.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Rakkar, the Frozen Talon.",
            check="route:a3-menacing-ritual",
        ),
        step(
            "Sprich danach mit Varric. Heb den Ritualschlüssel auf und plündere damit die Schatzkammer. Sammle Nachschub, dann schickt dich Varric zum Unheimlichen Dorf.",
            "Sprich danach mit Varric. Heb den Ritual Key auf und plündere damit die Schatzkammer. Sammle Supplies, dann schickt dich Varric zum Foreboding Village.",
            "Then speak to Varric. Pick up the Ritual Key and use it to loot the Treasury. Gather Supplies, then Varric sends you to the Foreboding Village.",
            check="run:a3-menacing-ritual-varric",
        ),
        RETURN_TO_ZIGGURAT,
    ),
    "foreboding village": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Lythara, den Launischen Speer.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Lythara, the Wayward Spear.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Lythara, the Wayward Spear.",
            check="route:a3-foreboding-village",
        ),
        step(
            "Sprich danach mit Varric. Heb den Kultistenschlüssel auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Cultist's Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Cultist's Key and use it to loot the Treasury.",
            check="run:a3-foreboding-village-varric",
        ),
        RETURN_TO_ZIGGURAT,
    ),
    "lost men ritual site": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Tek Bor Gug, den Knochenbeschwörer.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Tek Bor Gug, the Bonemancer.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Tek Bor Gug, the Bonemancer.",
            check="route:a4-lost-men-ritual",
        ),
        step(
            "Sprich danach mit Varric. Heb den Schlüssel der Verlorenen Männer auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Lost Men Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Lost Men Key and use it to loot the Treasury.",
            check="run:a4-lost-men-ritual-varric",
        ),
        RETURN_TO_KINGSMARCH,
    ),
    "kinfolk bestiary": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Gilgakire, die Sandpirscherin.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Gilgakire, the Sand Stalker.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Gilgakire, the Sand Stalker.",
            check="route:a4-kinfolk-bestiary",
        ),
        step(
            "Sprich danach mit Varric. Heb den Kinvolk-Schlüssel auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Kinfolk Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Kinfolk Key and use it to loot the Treasury.",
            check="run:a4-kinfolk-bestiary-varric",
        ),
        RETURN_TO_KINGSMARCH,
    ),
    "embattled tribe": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen.",
            "Make your battle preparations. Defeat the enemy troops.",
            check="route:a4-embattled-tribe",
        ),
        step(
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Nachschub, dann schickt dich Varric zum Plündererdorf.",
            "Sprich danach mit Varric. Plündere die Belohnungstruhen. Sammle Supplies, dann schickt dich Varric zum Raider Village.",
            "Then speak to Varric. Loot the reward chests. Gather Supplies, then Varric sends you to the Raider Village.",
            check="run:a4-embattled-tribe-varric",
        ),
        RETURN_TO_KINGSMARCH,
    ),
    "raider village": (
        step(
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Kaho, den Gefallenen Stammesführer.",
            "Bereite dich auf die Schlacht vor. Besiege die feindlichen Truppen und ihren Kommandanten Kaho, the Fallen Chieftain.",
            "Make your battle preparations. Defeat the enemy troops and their commander, Kaho, the Fallen Chieftain.",
            check="route:a4-raider-village",
        ),
        step(
            "Sprich danach mit Varric. Heb den Karui-Schlüssel auf und plündere damit die Schatzkammer.",
            "Sprich danach mit Varric. Heb den Karui Key auf und plündere damit die Schatzkammer.",
            "Then speak to Varric. Pick up the Karui Key and use it to loot the Treasury.",
            check="run:a4-raider-village-varric",
        ),
        RETURN_TO_KINGSMARCH,
    ),
}
