"""Quest steps and route choices for the Act 2 campaign focus card."""

from poe2_focus_steps import step


RATHBREAKER = "boss:rathbreaker"
ZARKA_WELCOME = "route:a2-outskirts"
CARAVAN_INTRO = "route:a2-caravan"
RUDJA = "boss:rudja"
RISU_RESCUE = "route:a2-mawdun-rescue"
BLOCKED_GATE = "run:a2-halani-blocked"
RISU_HAND_IN = "run:a2-caravan-gates"
ASALA_LEVERS = "run:a2-halani-asala"
JAMANRA_RISEN = "boss:jamanra-risen"
HORN_QUEST = "route:a2-halani"
TUSKS = "route:a2-bone-pits"
WATER = "route:a2-heart-keth"
RUBY = "route:a2-titan-grotto"
INGREDIENTS = "run:a2-caravan-ingredients"
HORN = "route:a2-caravan-horn"
SUN_RELIC = "run:a2-bone-pits-relic"
KABALA_RELIC = "run:a2-keth-relic"
LOST_CITY_RELIC = "run:a2-lost-city-relic"
CHARM_BONUS = "route:a2-titans-altar"
LETTER = "route:a2-deshar-letter"
LETTER_BOOK = "run:a2-caravan-letter"
BALBALA_BARYA = "route:a2-traitors-parchment"
WATCHFUL_BARYA = "route:a2-deshar-barya"
TRIAL_UNLOCK = "run:a2-caravan-trial"
RATTLECAGE = "boss:rattlecage"
ASCENDANCY_ALTAR = "run:focus-a2-ascendancy-altar"
TOR_GUL = "boss:tor-gul"
DREADNOUGHT_UNLOCK = "run:a2-caravan-dreadnought"
JAMANRA = "boss:jamanra"
ARENA_ASALA = "route:a2-jamanra"
ACT_THREE_UNLOCK = "run:a2-caravan-act3"


TO_CARAVAN = step(
    "Kehre zur Ardura-Karawane zurück.",
    "Kehre zur Ardura Caravan zurück.",
    "Return to the Ardura Caravan.", to="The Ardura Caravan",
)
TO_QUARRY = step(
    "Wähle auf der Wüstenkarte den Mawdun-Steinbruch und steig am Ausgang aus.",
    "Wähle auf der Desert Map Mawdun Quarry und steig am Ausgang aus.",
    "Select Mawdun Quarry on the Desert Map and leave the caravan.", to="Mawdun Quarry",
)
TO_MINE = step(
    "Folge den Brücken und Kontrollpunkten zur Mawdun-Mine.",
    "Folge den Brücken und Checkpoints zu Mawdun Mine.",
    "Follow the bridges and checkpoints into Mawdun Mine.", to="Mawdun Mine",
)
TO_PASSAGE = step(
    "Wähle auf der Wüstenkarte die Klamm der Verräterin.",
    "Wähle auf der Desert Map Traitor's Passage.",
    "Select Traitor's Passage on the Desert Map.", to="Traitor's Passage",
)
TO_HALANI = step(
    "Folge den breiten Treppen und Steinbrücken zu den Halani-Toren.",
    "Folge den breiten Treppen und Steinbrücken zu den Halani Gates.",
    "Follow the broad stairs and stone bridges to the Halani Gates.", to="The Halani Gates",
)
TO_BONE_PITS = step(
    "Folge der Felswand bis zu den Knochengruben.",
    "Folge der Felswand bis zu den Bone Pits.",
    "Follow the rock wall to the Bone Pits.", to="The Bone Pits",
)
TO_LOST_CITY = step(
    "Suche am Gebietsrand die Brücke zur Verlorenen Stadt.",
    "Suche am Gebietsrand die Brücke zur Lost City.",
    "Look near the edge for the bridge to the Lost City.", to="The Lost City",
)
TO_SHRINES = step(
    "Such die seitliche V-Brücke und folge ihr zum Ausgang in die Verschütteten Schreine.",
    "Such die seitliche V-Brücke und folge ihr zum Ausgang in die Buried Shrines.",
    "Find the V-shaped bridge and follow it to the exit into Buried Shrines.", to="Buried Shrines",
)
TO_GROTTO = step(
    "Nimm den freigelegten Eingang in die Grotte der Titanen.",
    "Nimm den freigelegten Eingang in die Titan Grotto.",
    "Take the unlocked entrance into the Titan Grotto.", to="The Titan Grotto",
)
TO_DESHAR = step(
    "Wähle Deshar auf der Wüstenkarte und steig am Ausgang aus.",
    "Wähle Deshar auf der Desert Map und steig am Ausgang aus.",
    "Select Deshar on the Desert Map and leave the caravan.", to="Deshar",
)
TO_MOURNING = step(
    "Durchquere die offenen Ruinen. Am gegenüberliegenden Rand liegt der Pfad der Trauernden.",
    "Durchquere die offenen Ruinen. Am gegenüberliegenden Rand liegt der Path of Mourning.",
    "Cross the open ruins. The Path of Mourning is at the far edge.", to="Path of Mourning",
)
TO_SPIRES = step(
    "Geh über die Stege zwischen den Terrassen bis zu den Spitzen von Deshar.",
    "Geh über die Stege zwischen den Terrassen bis zu den Spires of Deshar.",
    "Follow the walkways between the terraces to the Spires of Deshar.", to="The Spires of Deshar",
)
TO_DREADNOUGHT = step(
    "Wähle die Festungskarawane auf der Wüstenkarte und steig aus.",
    "Wähle den Dreadnought auf der Desert Map und steig aus.",
    "Select the Dreadnought on the Desert Map and leave the caravan.", to="The Dreadnought",
)
TO_MARSH = step(
    "Reise mit Asala in die Sandgetränkten Sümpfe.",
    "Reise mit Asala nach Sandswept Marsh.",
    "Travel with Asala to Sandswept Marsh.", to="Sandswept Marsh",
)
TO_WELL = step(
    "Aktiviere den Wegpunkt und durchquere die Höhle zum Brunnen der Seelen.",
    "Aktiviere den Waypoint und durchquere die Höhle zum Well of Souls.",
    "Activate the waypoint and cross the cave to the Well of Souls.", to="The Well of Souls",
)
TO_BADLANDS = step(
    "Kehre für die Stoßzähne zu den Mastodon-Ödlanden zurück. Dort liegt der Eingang zu den Knochengruben.",
    "Kehre für die Tusks zu den Mastodon Badlands zurück. Dort liegt der Eingang zu den Bone Pits.",
    "Return to the Mastodon Badlands for the tusks. The entrance to the Bone Pits is there.", to="Mastodon Badlands",
)
TO_TITAN_ALTAR = step(
    "Kehre für den Phiolenplatz mit beiden Relikten zum Medaillon im Tal der Titanen zurück.",
    "Kehre für den Charm Slot mit beiden Relics zum Medallion im Valley of the Titans zurück.",
    "Return to the Medallion in Valley of the Titans with both relics for the Charm Slot.",
    to="Valley of the Titans",
)

OUTSKIRTS_STEPS = (
    step(
        "Folge der Außenwand zum langen Aufgang. Besiege den Erdbrecher und weiche den Speerlinien seitlich aus.",
        "Folge der Außenwand zum langen Aufgang. Besiege Rathbreaker und weiche den Speerlinien seitlich aus.",
        "Follow the outer wall to the long climb. Defeat Rathbreaker and move sideways out of the spear lines.",
        check=RATHBREAKER,
    ),
    step(
        "Hol bei Zarka die ungeschnittene Fertigkeitengemme (Stufe 5) ab.",
        "Hol bei Zarka die Uncut Skill Gem (Stufe 5) ab.",
        "Claim the Level 5 Uncut Skill Gem from Zarka.", check=ZARKA_WELCOME, blocks_exit=True,
    ),
    step(
        "Besteige die Ardura-Karawane.", "Besteige die Ardura Caravan.",
        "Board the Ardura Caravan.", to="The Ardura Caravan",
    ),
)
RESCUE_STEPS = (
    step(
        "Folge ab dem Wegpunkt den durchgehenden Gleisen. Besiege Rudja und nimm die ungeschnittene Fertigkeitengemme mit.",
        "Folge ab dem Waypoint den durchgehenden Gleisen. Besiege Rudja und nimm die Uncut Skill Gem mit.",
        "Follow the connected rails from the waypoint. Defeat Rudja and take the Uncut Skill Gem.", check=RUDJA,
    ),
    step(
        "Öffne Risus Käfig und sprich mit ihr.", "Öffne Risus Käfig und sprich mit ihr.",
        "Open Risu's cage and speak to her.", check=RISU_RESCUE, blocks_exit=True,
    ),
    TO_CARAVAN,
)
GATE_STEPS = (
    step(
        "Ruf Asala herbei und begleite sie zu den Torhebeln. Falls sie zurückbleibt, geh kurz zum letzten Kontrollpunkt zurück.",
        "Ruf Asala herbei und begleite sie zu den Torhebeln. Falls sie zurückbleibt, geh kurz zum letzten Checkpoint zurück.",
        "Summon Asala and escort her to the gate levers. If she falls behind, go back briefly to the last checkpoint.",
        check=ASALA_LEVERS,
    ),
    step(
        "Kämpfe gegen Jamanra, den auferstandenen König, bis er sich zurückzieht. Weiche seinem Blitzstoß spät zur Seite aus.",
        "Kämpfe gegen Jamanra, the Risen King, bis er sich zurückzieht. Weiche seinem Blitzstoß spät zur Seite aus.",
        "Fight Jamanra, the Risen King until he retreats. Dodge sideways late when he thrusts with lightning.",
        check=JAMANRA_RISEN, blocks_exit=True,
    ),
    step(
        "Steig hinter der Arena die Treppe bis zum Sandsturm hinauf. Kehre von dort zur Ardura-Karawane zurück.",
        "Steig hinter der Arena die Treppe bis zum Sandsturm hinauf. Kehre von dort zur Ardura Caravan zurück.",
        "Take the stairs beyond the arena to the sandstorm, then return to the Ardura Caravan.", to="The Ardura Caravan",
    ),
)
SUN = step(
    "Sammle bei den Hyänen das Relikt des Sonnenclans für den Bonus im Tal der Titanen.",
    "Sammle bei den Hyänen das Sun Clan Relic für den Bonus im Valley of the Titans.",
    "Collect the Sun Clan Relic from hyenas for the bonus in Valley of the Titans.", check=SUN_RELIC, blocks_exit=True,
)
KABALA = step(
    "Sammle bei den Schlangen das Relikt des Kabala-Clans für den Bonus im Tal der Titanen.",
    "Sammle bei den Schlangen das Kabala Clan Relic für den Bonus im Valley of the Titans.",
    "Collect the Kabala Clan Relic from snakes for the bonus in Valley of the Titans.", check=KABALA_RELIC, blocks_exit=True,
)
KABALA_BONUS = (
    step(
        "Besiege Kabala, die Würgekönigin.", "Besiege Kabala, Constrictor Queen.",
        "Defeat Kabala, Constrictor Queen.", check="boss:kabala",
    ),
    step(
        "Heb Kabalas Buch der Spezialisierung auf und benutze es für +2 Waffenset-Fertigkeitspunkte.",
        "Heb Kabalas Book of Specialisation auf und benutze es für +2 Weapon Set Passive Skill Points.",
        "Pick up and use Kabala's Book of Specialisation for +2 Weapon Set Passive Skill Points.",
        check="route:a2-keth-kabala", blocks_exit=True,
    ),
)
BONE_PITS_STEPS = (
    step(
        "Geh am Knochenbogen zur gegenüberliegenden Wand. Besiege zuerst Iktab und dann Ekbab in der Schwarzrippengrube.",
        "Geh am Knochenbogen zur gegenüberliegenden Wand. Besiege zuerst Iktab und dann Ekbab im Blackrib Pit.",
        "Head past the bone arch to the far wall. Defeat Iktab first, then Ekbab in the Blackrib Pit.", check="boss:iktab-ekbab",
    ),
    step(
        "Heb die Mastodon-Stoßzähne für Zarka auf.", "Heb die Mastodon Tusks für Zarka auf.",
        "Collect the Mastodon Tusks for Zarka.", check=TUSKS, blocks_exit=True,
    ),
)
WATER_STEPS = (
    step(
        "Folge den Treppen hinab zu Halani. Besiege Azarian, den verstoßenen Sohn, und lass die Mitte zum Ausweichen frei.",
        "Folge den Treppen hinab zu Halani. Besiege Azarian, the Forsaken Son, und lass die Mitte zum Ausweichen frei.",
        "Follow the stairs down to Halani. Defeat Azarian, the Forsaken Son, and keep the centre clear for dodging.",
        check="boss:azarian",
    ),
    step(
        "Sprich mit Halani und entzünde die Statue mit der Ewig brennenden Glut. Heb die Essenz des Wassers für Zarka auf.",
        "Sprich mit Halani und entzünde die Statue mit den Everburning Cinders. Heb die Essence of Water für Zarka auf.",
        "Speak to Halani, use the Everburning Cinders to light the statue, and collect the Essence of Water for Zarka.",
        check=WATER, blocks_exit=True,
    ),
)
CHARM = step(
    "Setze beide Clan-Relikte ins Medaillon für +1 Phiolenplatz. Wähle 30 % erhöhte Phiolenfüllungen oder 30 % verlängerte Phiolen-Wirkdauer.",
    "Setze beide Clan Relics ins Medallion für +1 Charm Slot. Wähle 30 % erhöhte Charm Charges oder 30 % verlängerte Charm Effect Duration.",
    "Place both clan relics in the Medallion for +1 Charm Slot. Choose 30% increased Charm Charges gained or 30% increased Charm Effect Duration.",
    check=CHARM_BONUS, blocks_exit=True,
)
TITAN_SEALS = step(
    "Such die kurzen Schluchten bei den Titanenköpfen und aktiviere alle drei Uralten Siegel.",
    "Such die kurzen Schluchten bei den Titanenköpfen und aktiviere alle drei Ancient Seals.",
    "Find the short canyons near the titan heads and activate all three Ancient Seals.",
    check="route:a2-titans-seals", blocks_exit=True,
)
TITAN_STEPS = (
    step(
        "Überquere die lange Treppenbrücke zu Zalmarath, dem Koloss. Bleib im Kampf auf intakten Plattformen.",
        "Überquere die lange Treppenbrücke zu Zalmarath, the Colossus. Bleib im Kampf auf intakten Plattformen.",
        "Cross the long stair bridge to Zalmarath, the Colossus. Stay on intact platforms during the fight.",
        check="boss:zalmarath",
    ),
    step(
        "Heb den Flammenrubin für Zarka auf.", "Heb den Flame Ruby für Zarka auf.",
        "Collect the Flame Ruby for Zarka.", check=RUBY, blocks_exit=True,
    ),
)

LETTER_PICKUP = step(
    "Such die Gefallene Dekhara bei den Gebäuden am Turm und nimm ihren Abschiedsbrief mit.",
    "Such die Fallen Dekhara bei den Gebäuden am Turm und nimm den Final Letter mit.",
    "Find the Fallen Dekhara by the buildings near the tower and take the Final Letter.", check=LETTER, blocks_exit=True,
)
CLAIM_LETTER = step(
    "Gib den Abschiedsbrief Shambrin und benutze das Buch für +2 Waffenset-Fertigkeitspunkte.",
    "Gib den Final Letter Shambrin und benutze das Book of Specialisation für +2 Weapon Set Passive Skill Points.",
    "Give the Final Letter to Shambrin and use the book for +2 Weapon Set Passive Skill Points.",
    check=LETTER_BOOK, blocks_exit=True,
)
SPIRES_STEPS = (
    step(
        "Such am Seitensteg den Schrein der Schwestern von Garukhan und aktiviere ihn für +10 % Blitzwiderstand.",
        "Such am Seitensteg den Sisters of Garukhan-Schrein und aktiviere ihn für +10 % Lightning Resistance.",
        "Find the Sisters of Garukhan shrine off the side walkway and activate it for +10% Lightning Resistance.",
        check="route:a2-garukhan", blocks_exit=True,
    ),
    step(
        "Besiege Tor Gul, den Schänder, und weiche seinem Feueratem seitlich aus.",
        "Besiege Tor Gul, the Defiler, und weiche seinem Feueratem seitlich aus.",
        "Defeat Tor Gul, the Defiler, and dodge his fire breath sideways.", check=TOR_GUL, blocks_exit=True,
    ),
    TO_CARAVAN,
)
DREADNOUGHT_STEPS = (
    step(
        "Folge den Stegen bis zur Arena auf dem vordersten Wagen und besiege Jamanra. Geh im Sandsturm hinter Asalas Schild.",
        "Folge den Stegen bis zur Arena auf dem vordersten Wagen und besiege Jamanra. Geh im Sandsturm hinter Asalas Schild.",
        "Cross the gangways to the lead cart and defeat Jamanra. Shelter behind Asala's shield in the sandstorm.",
        check=JAMANRA,
    ),
    step(
        "Sprich nach dem Kampf mit Asala in der Arena.",
        "Sprich nach dem Kampf mit Asala in der Arena.",
        "Speak to Asala in the arena after the fight.", check=ARENA_ASALA, blocks_exit=True,
    ),
    TO_CARAVAN,
)
TRIAL_STEPS = (
    step(
        "Aktiviere den Wegpunkt und wähle am Altar eine passende Barya. Achte bei der Raumwahl auf deine Ehre.",
        "Aktiviere den Waypoint und wähle am Altar eine passende Barya. Achte bei der Raumwahl auf dein Honour.",
        "Activate the waypoint and select a suitable Barya at the altar. Protect your Honour when choosing rooms.",
        check="route:a2-sekhemas",
    ),
    step(
        "Besiege auf der ersten Ebene Klapperkäfig, den Erdreißer. Weiche aus, sobald der Boden aufbricht.",
        "Besiege auf der ersten Ebene Rattlecage, the Earthbreaker. Weiche aus, sobald der Boden aufbricht.",
        "Defeat Rattlecage, the Earthbreaker on the first floor. Move to clear ground when eruptions start.",
        check=RATTLECAGE,
    ),
    step(
        "Benutze den Aszendenzaltar und vergib deine ersten zwei Punkte.",
        "Benutze den Ascendancy Altar und vergib deine ersten zwei Punkte.",
        "Use the Ascendancy Altar and allocate your first two points.", check=ASCENDANCY_ALTAR, blocks_exit=True,
    ),
    TO_CARAVAN,
)

START_HORN = step(
    "Sprich nach dem Besuch am Sandsturm mit Zarka und Asala. Falls du den Sandsturm noch nicht erreicht hast, geh hinter Jamanras Arena die Treppe hinauf.",
    "Sprich nach dem Besuch am Sandsturm mit Zarka und Asala. Falls du den Sandsturm noch nicht erreicht hast, geh hinter Jamanras Arena die Treppe hinauf.",
    "Speak to Zarka and Asala after reaching the sandstorm. If you haven't reached it, take the stairs behind Jamanra's arena first.",
    check=HORN_QUEST, blocks_exit=True,
)
TURN_IN_INGREDIENTS = step(
    "Gib die Mastodon-Stoßzähne, die Essenz des Wassers und den Flammenrubin bei Zarka ab. Du bekommst für jede Zutat eine ungeschnittene Unterstützungsgemme und 400 Gold.",
    "Gib die Mastodon Tusks, die Essence of Water und den Flame Ruby bei Zarka ab. Du bekommst für jede Zutat eine Uncut Support Gem und 400 Gold.",
    "Give Zarka the Mastodon Tusks, Essence of Water and Flame Ruby. Each one earns you an Uncut Support Gem and 400 gold.", check=INGREDIENTS,
)
SOUND_HORN = step(
    "Hol das Horn der Vastiri bei Zarka. Reise zum Sandsturm, bleib an Bord und blase vorne das Horn. Sprich danach mit Asala.",
    "Hol das Horn of the Vastiri bei Zarka. Reise zum Sandsturm, bleib an Bord und blase vorne das Horn. Sprich danach mit Asala.",
    "Collect the Horn of the Vastiri from Zarka. Travel to the sandstorm, stay aboard and sound the horn at the front. Then speak to Asala.",
    check=HORN, blocks_exit=True,
)
HORN_BRANCHES = (
    (TUSKS, "Mastodon-Ödlande für die Mastodon-Stoßzähne", "Mastodon Badlands für die Mastodon Tusks",
     "Mastodon Badlands for the Mastodon Tusks", "Mastodon Badlands"),
    (WATER, "Keth für die Essenz des Wassers", "Keth für die Essence of Water",
     "Keth for the Essence of Water", "Keth"),
    (RUBY, "das Tal der Titanen für den Flammenrubin", "Valley of the Titans für den Flame Ruby",
     "Valley of the Titans for the Flame Ruby", "Valley of the Titans"),
)
HORN_AREAS = frozenset({
    "mastodon badlands", "bone pits", "lightless passage", "well of souls",
    "keth", "lost city", "buried shrines", "heart of keth", "valley of the titans", "titan grotto",
})
DESHAR_AREAS = frozenset({"deshar", "path of mourning", "spires of deshar"})
DREADNOUGHT_AREAS = frozenset({"dreadnought", "dreadnought vanguard"})


def _any_checked(checked, *checks):
    return any(checked.get(ident) for ident in checks)


def _horn_branches(checked):
    missing = [branch for branch in HORN_BRANCHES if not checked.get(branch[0])]
    if not missing:
        return TURN_IN_INGREDIENTS, SOUND_HORN, TO_DESHAR
    labels = []
    for column, conjunction in ((1, " oder "), (2, " oder "), (3, " or ")):
        names = [branch[column] for branch in missing]
        labels.append(conjunction.join((", ".join(names[:-1]), names[-1])) if len(names) > 1 else names[0])
    return (step(
        f"Wähle auf der Wüstenkarte {labels[0]}.",
        f"Wähle auf der Desert Map {labels[1]}.",
        f"Select {labels[2]} on the Desert Map.",
        to=missing[0][4] if len(missing) == 1 else None, leaves_area=True,
    ),)


def _horn_ready(checked):
    return _any_checked(checked, HORN, INGREDIENTS, "run:a2-grotto-ruby")


def _horn_started(checked):
    return _any_checked(checked, HORN_QUEST, TUSKS, WATER, RUBY) or _horn_ready(checked)


def _deshar_open(checked):
    return _any_checked(checked, HORN, LETTER, LETTER_BOOK, WATCHFUL_BARYA, "route:a2-garukhan", TOR_GUL,
                        "route:a2-tor-gul", DREADNOUGHT_UNLOCK, JAMANRA, ARENA_ASALA, ACT_THREE_UNLOCK)


def _rescue_handed_in(checked):
    return (_any_checked(checked, RISU_HAND_IN, ASALA_LEVERS, JAMANRA_RISEN)
            or _horn_started(checked) or _deshar_open(checked))


def _relics_ready(checked):
    return checked.get(SUN_RELIC) and _any_checked(checked, KABALA_RELIC, LOST_CITY_RELIC)


def _caravan_progress(checked, recent):
    if _any_checked(checked, JAMANRA, ARENA_ASALA, ACT_THREE_UNLOCK):
        if not _any_checked(checked, ARENA_ASALA, ACT_THREE_UNLOCK):
            return (step(
                "Falls du in der Arena noch nicht mit Asala gesprochen hast, geh dorthin zurück. Sprich danach draußen mit dem Verhüllten und Asala.",
                "Falls du in der Arena noch nicht mit Asala gesprochen hast, geh dorthin zurück. Sprich danach draußen mit dem Hooded One und Asala.",
                "If you haven't spoken to Asala in the arena, return there first. Then speak to the Hooded One and Asala outside.",
                check=ACT_THREE_UNLOCK, blocks_exit=True,
            ), TO_MARSH)
        return (
            step(
                "Geh von Bord und sprich mit dem Verhüllten. Sprich danach mit Asala.",
                "Geh von Bord und sprich mit dem Hooded One. Sprich danach mit Asala.",
                "Leave the caravan and speak to the Hooded One. Then talk to Asala.",
                check=ACT_THREE_UNLOCK, blocks_exit=True,
            ),
            TO_MARSH,
        )
    if _any_checked(checked, DREADNOUGHT_UNLOCK, "route:a2-tor-gul"):
        return (TO_DREADNOUGHT,)
    if checked.get(TOR_GUL):
        return (step(
            "Sprich mit Asala über den Sieg bei den Spitzen von Deshar.",
            "Sprich mit Asala über den Sieg bei den Spires of Deshar.",
            "Speak to Asala about the victory in the Spires of Deshar.",
            check=DREADNOUGHT_UNLOCK, blocks_exit=True,
        ), TO_DREADNOUGHT)
    if _deshar_open(checked):
        if "spires of deshar" in recent:
            return (step(
                "Kehre zu den Spitzen von Deshar zurück, solange der Schreinbonus oder Tor Gul noch offen ist.",
                "Kehre zu den Spires of Deshar zurück, solange der Schreinbonus oder Tor Gul noch offen ist.",
                "Return to the Spires of Deshar if the shrine bonus or Tor Gul is still outstanding.", to="The Spires of Deshar",
            ),)
        if "path of mourning" in recent:
            return (step(
                "Setze die Kampagne am Pfad der Trauernden fort.",
                "Setze die Kampagne im Path of Mourning fort.",
                "Resume the campaign in the Path of Mourning.", to="Path of Mourning",
            ),)
        return (SOUND_HORN, TO_DESHAR) if checked.get(HORN) else (TO_DESHAR,)
    if _horn_ready(checked):
        if checked.get(INGREDIENTS):
            return TURN_IN_INGREDIENTS, SOUND_HORN, TO_DESHAR
        return SOUND_HORN, TO_DESHAR
    if _horn_started(checked) or any(area in HORN_AREAS for area in recent):
        return _horn_branches(checked)
    if checked.get(JAMANRA_RISEN):
        return (START_HORN,)
    if any(area in DREADNOUGHT_AREAS for area in recent):
        return (step(
            "Ist die Festungskarawane bereits freigeschaltet, wähle sie auf der Wüstenkarte. Für die Freischaltung sprich nach Tor Gul mit Asala.",
            "Ist der Dreadnought bereits freigeschaltet, wähle ihn auf der Desert Map. Für die Freischaltung sprich nach Tor Gul mit Asala.",
            "If the Dreadnought is unlocked, select it on the Desert Map. To unlock it, defeat Tor Gul and speak to Asala.",
            leaves_area=True,
        ),)
    if any(area in DESHAR_AREAS for area in recent):
        return (step(
            "Setze die Kampagne in Deshar oder an deinem letzten Wegpunkt fort, wenn der Sandsturm bereits weg ist. Offene Schritte stehen auf der Wüstenkarte.",
            "Setze die Kampagne in Deshar oder an deinem letzten Waypoint fort, wenn der Sandsturm bereits weg ist. Offene Schritte stehen auf der Desert Map.",
            "If the sandstorm is gone, resume in Deshar or at your last waypoint. Check the Desert Map for any open quest steps.",
            leaves_area=True,
        ),)
    if (checked.get(RISU_HAND_IN) or checked.get(BALBALA_BARYA) or checked.get(ASALA_LEVERS)
            or "traitor's passage" in recent):
        if checked.get(ASALA_LEVERS):
            return (step(
                "Kehre über die Klamm der Verräterin zu Jamanra an den Halani-Toren zurück.",
                "Kehre über Traitor's Passage zu Jamanra an den Halani Gates zurück.",
                "Return through Traitor's Passage to Jamanra at the Halani Gates.", to="Traitor's Passage",
            ),)
        return (TO_PASSAGE,)
    if checked.get(RISU_RESCUE):
        return (step(
            "Sprich mit Risu und Asala. Zeigt die Wüstenkarte noch auf die versperrten Halani-Tore, sprich dort mit Asala.",
            "Sprich mit Risu und Asala. Zeigt die Desert Map noch auf die versperrten Halani Gates, sprich dort mit Asala.",
            "Speak to Risu and Asala. If the Desert Map still points to the blocked Halani Gates, speak to Asala there.",
            check=RISU_HAND_IN, blocks_exit=True,
        ), TO_PASSAGE)
    if _any_checked(checked, RUDJA, "route:a2-mawdun-rails", "route:a2-quarry") or "mawdun mine" in recent:
        return (step(
            "Kehre für Risu in die Mawdun-Mine zurück. Falls dir der Wegpunkt fehlt, geh über den Mawdun-Steinbruch.",
            "Kehre für Risu zu Mawdun Mine zurück. Falls dir der Waypoint fehlt, geh über Mawdun Quarry.",
            "Return to Mawdun Mine for Risu. If you haven't activated its waypoint, go via Mawdun Quarry.", to="Mawdun Mine",
        ),)
    if checked.get(BLOCKED_GATE) or "mawdun quarry" in recent:
        return (TO_QUARRY,)
    return (
        step(
            "Sprich beim ersten Besuch mit dem Verhüllten und Asala. Achte auf den goldenen Questmarker auf der Wüstenkarte.",
            "Sprich beim ersten Besuch mit dem Hooded One und Asala. Achte auf den goldenen Questmarker auf der Desert Map.",
            "On your first visit, speak to the Hooded One and Asala. Check the gold quest marker on the Desert Map.",
            check=CARAVAN_INTRO, blocks_exit=True,
        ),
        step(
            "Wähle den Mawdun-Steinbruch oder besuche zuerst die Halani-Tore, wenn der Questmarker dorthin zeigt.",
            "Wähle Mawdun Quarry oder besuche zuerst die Halani Gates, wenn der Questmarker dorthin zeigt.",
            "Select Mawdun Quarry, or visit the Halani Gates first if the quest marker points there.",
            leaves_area=True,
        ),
    )


def _caravan_steps(checked, recent):
    progress = _caravan_progress(checked, recent)
    hand_ins = ()
    if _any_checked(checked, LETTER, LETTER_BOOK):
        hand_ins += (CLAIM_LETTER,)
    if checked.get(LETTER) and not checked.get(LETTER_BOOK):
        return hand_ins + progress
    if (not _any_checked(checked, RATTLECAGE, ASCENDANCY_ALTAR, TRIAL_UNLOCK)
            and _any_checked(checked, BALBALA_BARYA, WATCHFUL_BARYA)
            and recent and recent[-1] in {"traitor's passage", "halani gates", "deshar"}):
        hand_ins += (step(
            "Optional: Zeig Zarka deine Barya für die Prüfung der Sekhemas. Du kannst den Wegpunkt holen und später zurückkehren.",
            "Optional: Zeig Zarka deine Barya für Trial of the Sekhemas. Du kannst den Waypoint holen und später zurückkehren.",
            "Optional: Show Zarka your Barya for the Trial of the Sekhemas. You can take the waypoint and return later.",
            check=TRIAL_UNLOCK,
        ),)
    return hand_ins + progress


def _halani_steps(checked, recent):
    if _horn_started(checked) or _deshar_open(checked):
        return (TO_CARAVAN,)
    if _any_checked(checked, ASALA_LEVERS, JAMANRA_RISEN) or recent[-1:] == ("traitor's passage",):
        return GATE_STEPS if not checked.get(JAMANRA_RISEN) else GATE_STEPS[1:]
    if checked.get(RISU_HAND_IN):
        return (step(
            "Kannst du Asala an den Hebeln rufen? Begleite sie durch das Tor. Falls du am versperrten Außentor stehst, reise über die Karawane in die Klamm der Verräterin.",
            "Kannst du Asala an den Hebeln rufen? Begleite sie durch das Tor. Falls du am versperrten Außentor stehst, reise über die Karawane in Traitor's Passage.",
            "If you can summon Asala by the levers, escort her through the gates. If you're at the blocked outer gate, take the caravan to Traitor's Passage.",
            check=ASALA_LEVERS,
        ), GATE_STEPS[1])
    return (step(
        "Sprich am versperrten Tor mit Asala.",
        "Sprich am versperrten Tor mit Asala.",
        "Speak to Asala at the blocked gate.", check=BLOCKED_GATE, blocks_exit=True,
    ), TO_CARAVAN)


FIXED_STEPS = {
    "vastiri outskirts": OUTSKIRTS_STEPS,
    "mawdun quarry": (TO_MINE,),
    "mawdun mine": RESCUE_STEPS,
    "path of mourning": (TO_SPIRES,),
    "spires of deshar": SPIRES_STEPS,
    "trial of the sekhemas": TRIAL_STEPS,
    "skull of the titan": (step(
        "Falls Farrow dich hierher geschickt hat, such den Höhleneingang zum Runengewölbe.",
        "Falls Farrow dich hierher geschickt hat, such den Höhleneingang zum Runic Vault.",
        "If Farrow sent you here, look for the cave entrance to the Runic Vault.", to="Runic Vault",
    ),),
    "runic vault": (
        step(
            "Räum das Runengewölbe und sprich mit Farrow, um Runen-Inschriften freizuschalten.",
            "Räum den Runic Vault und sprich mit Farrow, um Runic Inscriptions freizuschalten.",
            "Clear the Runic Vault and speak to Farrow to unlock Runic Inscriptions.", check="run:a2-skull-unlock",
        ),
        TO_CARAVAN,
    ),
}
ACT_TWO_ZONES = frozenset(FIXED_STEPS) | DREADNOUGHT_AREAS | {
    "ardura caravan", "traitor's passage", "halani gates", "mastodon badlands", "bone pits",
    "keth", "lost city", "buried shrines", "heart of keth", "valley of the titans", "titan grotto",
    "deshar", "lightless passage", "well of souls", "abyssal depths",
}


def act_two_steps(zone, checked, recent):
    """Keep local goals manual and preserve the player's choice of horn branch."""
    if zone == "ardura caravan":
        return _caravan_steps(checked, recent)
    if zone == "halani gates":
        return _halani_steps(checked, recent)
    if zone == "traitor's passage":
        if not _any_checked(checked, BALBALA_BARYA, RATTLECAGE, ASCENDANCY_ALTAR, TRIAL_UNLOCK, WATCHFUL_BARYA):
            if checked.get("boss:balbala"):
                return (step(
                    "Optional: Nimm Balbalas Barya für die Prüfung der Sekhemas mit.",
                    "Optional: Nimm Balbala's Barya für Trial of the Sekhemas mit.",
                    "Optional: Collect Balbala's Barya for the Trial of the Sekhemas.", check=BALBALA_BARYA,
                ), TO_HALANI)
            return (step(
                "Optional: Gelbe Papiersiegel markieren Balbalas Abzweig. Löse drei Runensiegel, besiege Balbala und nimm ihre Barya mit.",
                "Optional: Gelbe Papiersiegel markieren Balbalas Abzweig. Löse drei Runic Seals, besiege Balbala und nimm Balbala's Barya mit.",
                "Optional: Yellow papers mark the fork for Balbala. Open three Runic Seals, defeat Balbala and pick up her Barya.",
                check=BALBALA_BARYA,
            ), TO_HALANI)
        return (TO_HALANI,)
    if zone == "vastiri outskirts":
        if checked.get(ZARKA_WELCOME):
            return OUTSKIRTS_STEPS[1:]
        if _any_checked(checked, CARAVAN_INTRO, RISU_RESCUE) or _rescue_handed_in(checked):
            return OUTSKIRTS_STEPS[-1:]
    if zone in {"mawdun quarry", "mawdun mine"}:
        if checked.get(RISU_RESCUE):
            return RESCUE_STEPS[1:] if zone == "mawdun mine" else (TO_CARAVAN,)
        if _rescue_handed_in(checked):
            return (TO_CARAVAN,)
    if zone == "mastodon badlands":
        return (TO_CARAVAN,) if checked.get(TUSKS) or _horn_ready(checked) else (TO_BONE_PITS,)
    if zone == "bone pits":
        tasks = () if checked.get(TUSKS) or _horn_ready(checked) else BONE_PITS_STEPS
        if not checked.get(CHARM_BONUS):
            tasks += (SUN,)
        return tasks + (TO_CARAVAN,)
    if zone == "keth":
        tasks = KABALA_BONUS[1:] if checked.get("route:a2-keth-kabala") else KABALA_BONUS
        if not _any_checked(checked, LOST_CITY_RELIC, CHARM_BONUS):
            tasks += (KABALA,)
        return tasks + ((TO_CARAVAN,) if checked.get(WATER) or _horn_ready(checked) else (TO_LOST_CITY,))
    if zone == "lost city":
        tasks = ()
        if not _any_checked(checked, KABALA_RELIC, CHARM_BONUS):
            tasks = (step(
                "Fehlt dir das Relikt des Kabala-Clans? Sammle es bei den Schlangengruppen für den Bonus im Tal der Titanen.",
                "Fehlt dir das Kabala Clan Relic? Sammle es bei den Schlangengruppen für den Bonus im Valley of the Titans.",
                "If you still need the Kabala Clan Relic, collect it from serpent packs for the bonus in Valley of the Titans.",
                check=LOST_CITY_RELIC, blocks_exit=True,
            ),)
        return tasks + ((TO_CARAVAN,) if checked.get(WATER) or _horn_ready(checked) else (TO_SHRINES,))
    if zone in {"buried shrines", "heart of keth"}:
        return ((WATER_STEPS[-1], TO_CARAVAN) if checked.get(WATER) else
                (TO_CARAVAN,) if _horn_ready(checked) else WATER_STEPS + (TO_CARAVAN,))
    if zone == "valley of the titans":
        tasks = (CHARM,) if _relics_ready(checked) or checked.get(CHARM_BONUS) else ()
        if checked.get(RUBY) or _horn_ready(checked):
            return tasks + (TO_CARAVAN,)
        return tasks + (TITAN_SEALS, TO_GROTTO)
    if zone == "titan grotto":
        onward = TO_TITAN_ALTAR if _relics_ready(checked) and not checked.get(CHARM_BONUS) else TO_CARAVAN
        if checked.get(RUBY):
            return TITAN_STEPS[-1], onward
        return (onward,) if _horn_ready(checked) else TITAN_STEPS + (onward,)
    if zone == "deshar":
        return (LETTER_PICKUP, TO_MOURNING) if not checked.get(LETTER_BOOK) else (TO_MOURNING,)
    if zone == "spires of deshar" and not checked.get(TOR_GUL) and _any_checked(
            checked, "route:a2-tor-gul", DREADNOUGHT_UNLOCK, JAMANRA, ARENA_ASALA, ACT_THREE_UNLOCK):
        return SPIRES_STEPS[0], TO_CARAVAN
    if zone == "trial of the sekhemas" and _any_checked(checked, RATTLECAGE, ASCENDANCY_ALTAR):
        return TRIAL_STEPS[1:]
    if zone in DREADNOUGHT_AREAS:
        if _any_checked(checked, ACT_THREE_UNLOCK, ARENA_ASALA):
            return (TO_CARAVAN,)
        return DREADNOUGHT_STEPS
    if zone == "skull of the titan" and checked.get("run:a2-skull-unlock"):
        return (TO_CARAVAN,)
    if zone == "lightless passage":
        if checked.get("run:a2-well-unlock"):
            return (TO_CARAVAN if checked.get(TUSKS) or _horn_ready(checked) else TO_BADLANDS,)
        return (TO_WELL,)
    if zone == "well of souls":
        return (step(
            "Enthülle optional am Brunnen der Seelen eine Entweihung und wähle einen der drei Werte.",
            "Enthülle optional am Well of Souls einen Desecrated Modifier und wähle einen der drei Werte.",
            "Optionally reveal a Desecrated Modifier at the Well of Souls, then choose one of the three modifiers.",
            check="run:a2-well-unlock",
        ), TO_CARAVAN if checked.get(TUSKS) or _horn_ready(checked) else TO_BADLANDS)
    if zone == "abyssal depths":
        return (step(
            "Besiege den verstärkten seltenen Gegner und öffne die Truhen.",
            "Besiege den verstärkten seltenen Gegner und öffne die Troves.",
            "Defeat the enhanced rare and open the troves.",
            check="run:a2-abyssal-depths-troves",
        ), step(
            "Kehre zum Gebiet zurück, aus dem du gekommen bist.",
            "Kehre zum Gebiet zurück, aus dem du gekommen bist.",
            "Return to the area you came from.",
            leaves_area=True,
        ))
    return FIXED_STEPS.get(zone, ())
