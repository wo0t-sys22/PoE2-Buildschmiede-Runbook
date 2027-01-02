"""Act 3 focus steps for the campaign HUD."""

from poe2_focus_steps import step


CORE_TAKEN = "route:a3-zi-coatl"
CORE_PLACED = "run:focus-a3-core-placed"
MATLAN_LEVER = "route:a3-matlan"
IDOL_TAKEN = "route:a3-apex"
IDOL_TURNED_IN = "run:a3-town-kopec"
ALVA_AT_KOPEC = "route:a3-kopec"
GATEWAY = "run:a3-town-gateway"
DORYANI_DIALOGUE = "route:a3-doryani"
POISON_TAKEN = "run:a3-venom-layout"
POISON_TURNED_IN = "run:a3-town-poison"
BOG_REWARD = "route:a3-ignagduk"
VAULT_REWARD = "route:a3-molten-vault"
CHAOS_ENTRY = "route:a3-chaos-temple"
CHAOS_REWARD = "route:a3-chaos-trial"
HEART_TAKEN = "route:a3-utzaal-heart"
HEART_USED = "route:a3-aggorat"
REFUGE_REWARD = "route:a3-mystic-refuge"
A3_RUNESTONES = ("run:a3-jungle-runestone", "run:a3-venom-runestone", "run:a3-bog-runestone")
A3_BEACONS = (
    "run:a3-jungle-main-beacon", "run:a3-venom-servi-beacon", "run:a3-infested-alva-beacon",
    "run:a3-wetlands-main-beacon", "run:a3-zi-coatl-beacon", "run:a3-matlan-beacon",
)

TOWN = step(
    "Kehre ins Zikkurat-Lager zurück.", "Kehre ins Ziggurat Encampment zurück.",
    "Return to Ziggurat Encampment.", to="Ziggurat Encampment",
)
JUNGLE = step(
    "Kehre zu den Dschungelruinen zurück.", "Kehre nach Jungle Ruins zurück.",
    "Return to Jungle Ruins.", to="Jungle Ruins",
)
MATLAN = step(
    "Folge dem geöffneten Durchgang in die Matlan-Wasserwege.",
    "Folge dem geöffneten Durchgang in die Matlan Waterways.",
    "Take the opened passage into the Matlan Waterways.", to="The Matlan Waterways",
)
WETLANDS = step(
    "Folge dem Gebietsrand zum Übergang in die Feuchtlande der Chimären.",
    "Folge dem Gebietsrand zum Übergang in die Chimeral Wetlands.",
    "Follow the outer edge to the Chimeral Wetlands exit.", to="Chimeral Wetlands",
)
MACHINARIUM = step(
    "Nimm den Ausgang hinter Xyclucians Arena zu Jiquanis Machinarium.",
    "Nimm den Ausgang hinter Xyclucians Arena zu Jiquani’s Machinarium.",
    "Take the exit behind Xyclucian’s arena to Jiquani’s Machinarium.", to="Jiquani's Machinarium",
)
DROWNED_CITY = step(
    "Geh über die Treppen unten im Lager zur Versunkenen Stadt.",
    "Geh über die Treppen unten im Lager zur Drowned City.",
    "Head down the camp stairs and take the exit to the Drowned City.", to="The Drowned City",
)
KOPEC = step(
    "Nimm das Tor hinter Alva zum Tempel von Kopec.", "Nimm das Tor hinter Alva zum Temple of Kopec.",
    "Take the door behind Alva to the Temple of Kopec.", to="Temple of Kopec",
)
TIME_PORTAL = step(
    "Geh durch das Zeitportal ins Zikkurat-Lager (Vergangenheit).",
    "Geh durch das Zeitportal ins Ziggurat Encampment (Past).",
    "Take the time portal to Ziggurat Encampment (Past).", to="Ziggurat Encampment (Past)",
)
UTZAAL = step(
    "Geh vom Zeitportal die Treppen hinunter und nimm den unteren Ausgang nach Utzaal.",
    "Geh vom Zeitportal die Treppen hinunter und nimm den unteren Ausgang nach Utzaal.",
    "Go down the stairs from the time portal and take the lower exit to Utzaal.", to="Utzaal",
)
KINGSMARCH = step(
    "Reise mit Alva nach Königsmark in Akt 4.", "Reise mit Alva nach Kingsmarch in Akt 4.",
    "Travel with Alva to Kingsmarch in Act 4.", to="Kingsmarch",
)
RESUME_WAYPOINT = step(
    "Setze die Kampagne über den Wegpunkt bei deinem aktuellen Questziel fort.",
    "Setze die Kampagne über den Waypoint bei deinem aktuellen Questziel fort.",
    "Use the Waypoint to resume the campaign at your current quest objective.",
    leaves_area=True,
)
VAAL_PORTAL_HINTS = (
    "Ein offenes Portal führt optional zu den Vaal-Ruinen.",
    "Ein offenes Portal führt optional zu den Vaal Ruins.",
    "An open portal is an optional detour to Vaal Ruins.",
)

POISON_TURN_IN = step(
    "Gib das Orok-Gift bei Servi ab und benutze das gewählte Giftgemisch für deinen dauerhaften Bonus.",
    "Gib das Orok Poison bei Servi ab und benutze den gewählten Venom Draught für deinen permanenten Bonus.",
    "Give Servi the Orok Poison and use the draught you choose for its permanent bonus.",
    check=POISON_TURNED_IN, blocks_exit=True,
)
SPEAR_TURN_IN = step(
    "Gib Ignagduks Geisterspeer bei Servi ab und wähle eine magische Phiole.",
    "Gib Ignagduk’s Ghastly Spear bei Servi ab und wähle einen magischen Charm.",
    "Give Ignagduk’s Ghastly Spear to Servi and choose a magic Charm.", check="run:a3-town-spear",
)
HAMMER_TURN_IN = step(
    "Gib den Hammer von Kamasa bei Oswald ab, um die Schmiedemeister-Werkbank freizuschalten. Du bekommst auch eine ungeschnittene Fertigkeitengemme (Stufe 11), eine Handwerkersphäre und 1000 Gold.",
    "Gib den Hammer of Kamasa bei Oswald ab, um die Forgemaster's Bench freizuschalten. Du bekommst auch eine Uncut Skill Gem (Stufe 11), einen Artificer's Orb und 1000 Gold.",
    "Give the Hammer of Kamasa to Oswald to unlock the Forgemaster's Bench. You also get an Uncut Skill Gem (level 11), an Artificer's Orb and 1000 gold.", check=VAULT_REWARD,
)
TOWN_FINALE = step(
    "Folge den Gesprächsmarkern bei Doryani, Alva und dem Verhüllten, bis Alva die Weiterreise anbietet.",
    "Folge den Gesprächsmarkern bei Doryani, Alva und dem Hooded One, bis Alva die Weiterreise anbietet.",
    "Follow the dialogue markers with Doryani, Alva and the Hooded One until Alva offers to travel.",
    check="run:a3-town-finale", blocks_exit=True,
)


AREA_STEPS = {
    "sandswept marsh": (
        step("Sprich mit dem Verhüllten, wenn er einen Questmarker hat. Überquere dann den Sumpf zum Zikkurat-Lager.",
             "Sprich mit dem Hooded One, wenn er einen Questmarker hat. Überquere dann den Sumpf zum Ziggurat Encampment.",
             "Talk to the Hooded One if he has a quest marker, then cross the marsh to Ziggurat Encampment.",
             to="Ziggurat Encampment"),
    ),
    "venom crypts": (
        step("Such in den Seitenkammern nach der Leiche mit dem Orok-Gift und heb es auf.",
             "Such in den Seitenkammern nach der Leiche mit dem Orok Poison und heb es auf.",
             "Search the side chambers for the body with the Orok Poison and pick it up.", check=POISON_TAKEN,
             blocks_exit=True),
        TOWN,
    ),
    "trial of chaos": (
        step("Schließe alle vier Runden der Kampagnenprüfung ab und hol die Aszendenzbelohnung ab.",
             "Schließe alle vier Runden der Kampagnenprüfung ab und hol die Ascendancy-Belohnung ab.",
             "Clear all four rounds of the campaign trial and claim the Ascendancy reward.", check=CHAOS_REWARD,
             blocks_exit=True),
        step("Kehre zum Tempel des Chaos zurück.", "Kehre zum Temple of Chaos zurück.",
             "Return to the Temple of Chaos.", to="The Temple of Chaos"),
    ),
    "jiquani's machinarium": (
        step("Setze Alvas kleinen Seelenkern am Steinaltar ein. Such einen weiteren für die Tür zu Jiquanis Heiligtum.",
             "Setze Alvas Small Soul Core am Stone Altar ein. Such einen weiteren für die Tür zu Jiquani’s Sanctum.",
             "Use Alva’s Small Soul Core at the Stone Altar. Find another for the door to Jiquani’s Sanctum.",
             check="route:a3-machinarium"),
        step("Optional · Öffne Schwarzkiefers Raum mit einem zusätzlichen Kern. Besiege ihn und benutze den Flammenkern für dauerhaft +10 % Feuerwiderstand.",
             "Optional · Öffne Blackjaws Raum mit einem zusätzlichen Kern. Besiege ihn und benutze den Flame Core für dauerhaft +10 % Fire Resistance.",
             "Optional · Open Blackjaw's room with a spare core. Defeat him and use the Flame Core for a permanent +10% Fire Resistance.",
             check="route:a3-blackjaw"),
        step("Öffne mit dem übrigen kleinen Seelenkern die Tür zu Jiquanis Heiligtum.",
             "Öffne mit dem übrigen Small Soul Core die Tür zu Jiquani’s Sanctum.",
             "Open the door to Jiquani’s Sanctum with the Small Soul Core.", to="Jiquani's Sanctum"),
    ),
    "jiquani's sanctum": (
        step("Setze auf jeder Seite einen mittleren Seelenkern in den Generator ein. Aktiviere dann den großen Kern bei Alva.",
             "Setze auf jeder Seite einen Medium Soul Core in den Generator ein. Aktiviere dann den großen Kern bei Alva.",
             "Put a Medium Soul Core in the generator on each side, then activate the large core at Alva.",
             check="run:a3-sanctum-generators"),
        step("Besiege Zicoatl. Wechsle bei den Energiemustern früh auf freie Bodenfelder.",
             "Besiege Zicoatl. Wechsle bei den Energiemustern früh auf freie Bodenfelder.",
             "Defeat Zicoatl. Move to clear ground early when the energy patterns appear.", check="boss:zicoatl"),
        step("Heb den großen Seelenkern auf. Du brauchst ihn am Steinaltar.",
             "Heb den Large Soul Core auf. Du brauchst ihn am Stone Altar.",
             "Pick up the Large Soul Core. You need it at the Stone Altar.", check=CORE_TAKEN, blocks_exit=True),
        JUNGLE,
    ),
    "molten vault": (
        step("Besiege Mektul, bevor dir die Lava den Platz nimmt. Heb den Hammer von Kamasa auf.",
             "Besiege Mektul, bevor dir die Lava den Platz nimmt. Heb den Hammer of Kamasa auf.",
             "Defeat Mektul before the lava cuts off your space. Pick up the Hammer of Kamasa.", check="boss:mektul",
             blocks_exit=True),
        TOWN,
    ),
    "apex of filth": (
        step("Besiege die Königin des Unflats. Weiche ihrer Rolle seitlich aus und meide Giftflächen.",
             "Besiege die Queen of Filth. Weiche ihrer Rolle seitlich aus und meide Giftflächen.",
             "Defeat the Queen of Filth. Dodge her roll sideways and keep clear of the poison pools.",
             check="boss:queen-filth"),
        step("Heb den Tempeltür-Götzen der Königin auf. Alva braucht ihn unten im Lager.",
             "Heb das Temple Door Idol der Königin auf. Alva braucht es unten im Lager.",
             "Pick up the Queen’s Temple Door Idol. Alva needs it downstairs in camp.", check=IDOL_TAKEN,
             blocks_exit=True),
        TOWN,
    ),
    "temple of kopec": (
        step("Besiege Ketzuli auf der oberen Etage. Geh beim Strahl früh in Deckung.",
             "Besiege Ketzuli auf der oberen Etage. Geh beim Strahl früh in Deckung.",
             "Defeat Ketzuli on the upper floor. Move behind cover early when he prepares the beam.",
             check="boss:ketzuli"),
        step("Sprich nach dem Kampf mit Alva und warte auf den nächsten Questschritt.",
             "Sprich nach dem Kampf mit Alva und warte auf den nächsten Questschritt.",
             "Speak to Alva after the fight and wait for the next quest step.", check=ALVA_AT_KOPEC, blocks_exit=True),
        TOWN,
    ),
    "utzaal": (
        step("Folge der Hauptstraße über die Brücke und besiege Viper Napuatzi am Engpass.",
             "Folge der Hauptstraße über die Brücke und besiege Viper Napuatzi am Engpass.",
             "Follow the main road across the bridge and defeat Viper Napuatzi at the chokepoint.", check="boss:viper"),
        step("Optional · Heb das Opferherz auf, falls es fällt. Du kannst es auch in Aggorat finden.",
             "Optional · Heb das Sacrificial Heart auf, falls es fällt. Du kannst es auch in Aggorat finden.",
             "Optional · Pick up the Sacrificial Heart if it drops. You can also find it in Aggorat.", check=HEART_TAKEN),
        step("Nimm den Ausgang nach Aggorat.", "Nimm den Ausgang nach Aggorat.",
             "Take the exit to Aggorat.", to="Aggorat"),
    ),
    "aggorat": (
        step("Optional · Setze Opferherz und Opferdolch am Opferaltar ein für dauerhaft +2 Waffenset-Fertigkeitspunkte. Das Herz kann auch hier fallen.",
             "Optional · Setze Sacrificial Heart und Sacrificial Dagger am Sacrificial Altar ein für dauerhaft +2 Weapon Set Passive Skill Points. Das Herz kann auch hier fallen.",
             "Optional · Use the Sacrificial Heart and Dagger at the Sacrificial Altar for a permanent +2 weapon set passive skill points. The heart can also drop here.",
             check=HEART_USED),
        step("Folge der Außenkante der Pyramide zu den Schwarzen Kammern.",
             "Folge der Außenkante der Pyramide zu den Black Chambers.",
             "Follow the outside edge of the pyramid to the Black Chambers.", to="The Black Chambers"),
    ),
    "black chambers": (
        step("Folge den Hauptgängen zur Arena und besiege Doryani. Wechsle beim Maschinenangriff früh auf freie Felder.",
             "Folge den Hauptgängen zur Arena und besiege Doryani. Wechsle beim Maschinenangriff früh auf freie Felder.",
             "Follow the main corridors to the arena and defeat Doryani. Move to clear ground early during the machine attacks.",
             check="boss:doryani"),
        step("Sprich nach dem Kampf mit Doryani, sobald der Questmarker da ist.",
             "Sprich nach dem Kampf mit Doryani, sobald der Questmarker da ist.",
             "Talk to Doryani after the fight when his quest marker appears.", check=DORYANI_DIALOGUE, blocks_exit=True),
        TOWN,
    ),
    "mystic refuge": (
        step("Räum die Zuflucht, sprich mit Farrow und studiere das Runenwissen für einzigartige Gegenstände.",
             "Räum Mystic Refuge, sprich mit Farrow und studiere das Runenwissen für Uniques.",
             "Clear Mystic Refuge, talk to Farrow and study the Runic Knowledge for unique items.",
             check=REFUGE_REWARD, blocks_exit=True),
        RESUME_WAYPOINT,
    ),
    "vaal ruins": (
        step("Lege an der Tempelkonsole einen verbundenen Weg für deinen Tempelbesuch.",
             "Lege an der Temple Console einen verbundenen Weg für deinen Tempelbesuch.",
             "Place a connected path at the Temple Console for your temple visit.", check="route:a3-vaal-ruins"),
        RESUME_WAYPOINT,
    ),
    **{zone: (
        step("Folge dem Weg aus deinen Raumkarten. Säubere die Räume und öffne die Truhen.",
             "Folge dem Weg aus deinen Raumkarten. Säubere die Räume und öffne die Truhen.",
             "Follow the path of your room cards. Clear the rooms and open the chests.", check=f"run:{ident}-start"),
        step("Benutze jede Werkbank, bevor du gehst: Beim Verlassen verschwinden Räume.",
             "Benutze jede Crafting Bench, bevor du gehst: Beim Verlassen verschwinden Räume.",
             "Use every crafting bench before you leave: rooms disappear when you go.", check=f"route:{ident}"),
        RESUME_WAYPOINT,
    ) for zone, ident in (("atziri's temple", "a3-atziris-temple"), ("lost temple", "a3-lost-temple"))},
}

# A saved later milestone can resume a route with older checklist rows left open.
RESUME_MILESTONES = {
    "jiquani's sanctum": (CORE_TAKEN, "boss:zicoatl"),
    "apex of filth": (IDOL_TAKEN,),
    "temple of kopec": (ALVA_AT_KOPEC,),
    "black chambers": (DORYANI_DIALOGUE,),
}
FINISHED_DETOURS = {
    "venom crypts": (POISON_TURNED_IN, "route:a3-venom-servi"),
    "jiquani's sanctum": (CORE_PLACED, MATLAN_LEVER),
    "molten vault": (VAULT_REWARD, "run:a3-town-reforge"),
    "apex of filth": (IDOL_TURNED_IN,),
    "temple of kopec": (GATEWAY,),
    "black chambers": (TOWN_FINALE.check,),
}


def _main_town_steps(checked, recent):
    last = recent[-1] if recent else ""
    if checked.get(DORYANI_DIALOGUE) or checked.get(TOWN_FINALE.check):
        return TOWN_FINALE, KINGSMARCH
    if last == "black chambers" or checked.get("boss:doryani"):
        return (step("Hast du nach dem Kampf mit Doryani gesprochen? Folge dann hier den Gesprächsmarkern, bis Alva die Weiterreise anbietet. Sonst kehr zu Doryani zurück.",
                     "Hast du nach dem Kampf mit Doryani gesprochen? Folge dann hier den Gesprächsmarkern, bis Alva die Weiterreise anbietet. Sonst kehr zu Doryani zurück.",
                     "If you spoke to Doryani after the fight, follow the dialogue markers here until Alva offers to travel. Otherwise, return to Doryani.",
                     check=TOWN_FINALE.check, blocks_exit=True), KINGSMARCH)
    if any(checked.get(key) for key in (ALVA_AT_KOPEC, GATEWAY, "boss:viper", HEART_USED)):
        return (TIME_PORTAL,)
    if last == "temple of kopec" or checked.get("boss:ketzuli"):
        return (step("Hat Alva das Zeitportal geöffnet? Geh hindurch. Falls es geschlossen ist, sprich nach dem Kampf mit Alva im Tempel von Kopec.",
                     "Hat Alva das Zeitportal geöffnet? Geh hindurch. Falls es geschlossen ist, sprich nach dem Kampf mit Alva im Temple of Kopec.",
                     "If Alva opened the time portal, go through. If it is closed, speak to Alva after the fight in the Temple of Kopec.",
                     leaves_area=True),)
    if checked.get(IDOL_TAKEN) or checked.get(IDOL_TURNED_IN) or last == "apex of filth":
        return (
            step("Gib Alva unten an der Treppe den Tempeltür-Götzen der Königin. Falls er fehlt, kehr zum Gipfel des Unflats zurück.",
                 "Gib Alva unten an der Treppe das Temple Door Idol der Königin. Falls es fehlt, kehr nach Apex of Filth zurück.",
                 "Give Alva the Queen’s Temple Door Idol at the bottom of the stairs. If it is missing, return to Apex of Filth.",
                 check=IDOL_TURNED_IN, blocks_exit=True),
            KOPEC,
        )
    if checked.get(MATLAN_LEVER) or checked.get("run:a3-town-drowned") or last in {"drowned city", "molten vault"}:
        return (
            step("Sprich unten an der Treppe mit Alva, wenn sie einen Questmarker hat.",
                 "Sprich unten an der Treppe mit Alva, wenn sie einen Questmarker hat.",
                 "Talk to Alva at the bottom of the stairs if she has a quest marker.", check="run:a3-town-drowned"),
            DROWNED_CITY,
        )
    if last in {"matlan waterways", "azak bog"}:
        return (step("Hast du den Kanalhebel betätigt? Geh zu Alva unten an der Treppe. Sonst kehr in die Matlan-Wasserwege zurück.",
                     "Hast du den Kanalhebel betätigt? Geh zu Alva unten an der Treppe. Sonst kehr in die Matlan Waterways zurück.",
                     "If you pulled the canal lever, go downstairs to Alva. Otherwise, return to the Matlan Waterways."),)
    if checked.get(CORE_PLACED):
        return (MATLAN,)
    if checked.get(CORE_TAKEN):
        return (JUNGLE,)
    if last == "jiquani's sanctum" or checked.get("boss:zicoatl"):
        return (step("Hast du den großen Seelenkern? Bring ihn zum Steinaltar in den Dschungelruinen. Sonst hol ihn in Jiquanis Heiligtum.",
                     "Hast du den Large Soul Core? Bring ihn zum Stone Altar in Jungle Ruins. Sonst hol ihn in Jiquani’s Sanctum.",
                     "If you have the Large Soul Core, bring it to the Stone Altar in Jungle Ruins. Otherwise, collect it in Jiquani’s Sanctum."),)
    if last in ACT_THREE_ZONES - {"sandswept marsh", "venom crypts", "jungle ruins"}:
        return (RESUME_WAYPOINT,)
    return (
        step("Sprich mit Alva, Oswald und dem Verhüllten, wenn sie einen Questmarker haben.",
             "Sprich mit Alva, Oswald und dem Hooded One, wenn sie einen Questmarker haben.",
             "Talk to Alva, Oswald and the Hooded One if they have quest markers.", check="route:a3-town"),
        step("Nimm den oberen Ausgang zu den Dschungelruinen.",
             "Nimm den oberen Ausgang nach Jungle Ruins.",
             "Take the upper exit to Jungle Ruins.", to="Jungle Ruins"),
    )


def _town_steps(checked, recent):
    last = recent[-1] if recent else ""
    hand_ins = []
    if checked.get(POISON_TAKEN) and not checked.get("route:a3-venom-servi"):
        hand_ins.append(POISON_TURN_IN)
    elif last == "venom crypts" and not checked.get("route:a3-venom-servi"):
        hand_ins.append(step("Wenn du Orok-Gift dabeihast, gib es Servi und benutze das gewählte Giftgemisch.",
                             "Wenn du Orok Poison dabeihast, gib es Servi und benutze den gewählten Venom Draught.",
                             "If you have the Orok Poison, give it to Servi and use the draught you choose.",
                             check=POISON_TURNED_IN))
    if checked.get(BOG_REWARD):
        hand_ins.append(SPEAR_TURN_IN)
    elif last == "azak bog":
        hand_ins.append(step("Wenn du Ignagduks Geisterspeer dabeihast, gib ihn bei Servi ab.",
                             "Wenn du Ignagduk’s Ghastly Spear dabeihast, gib ihn bei Servi ab.",
                             "If you have Ignagduk’s Ghastly Spear, turn it in with Servi.", check=SPEAR_TURN_IN.check))
    if checked.get("boss:mektul") and not checked.get("run:a3-town-reforge"):
        hand_ins.append(HAMMER_TURN_IN)
    elif last == "molten vault" and not checked.get("run:a3-town-reforge"):
        hand_ins.append(step("Wenn du den Hammer von Kamasa dabeihast, gib ihn bei Oswald ab.",
                             "Wenn du den Hammer of Kamasa dabeihast, gib ihn bei Oswald ab.",
                             "If you have the Hammer of Kamasa, turn it in with Oswald.", check=VAULT_REWARD))
    return (*hand_ins, *_main_town_steps(checked, recent))


def _jungle_steps(checked, recent):
    last = recent[-1] if recent else ""
    silverfist = step(
        "Optional · Besiege die Mächtige Silberfaust und benutze das Buch der Spezialisierung für dauerhaft +2 Waffenset-Fertigkeitspunkte.",
        "Optional · Besiege Mighty Silverfist und benutze das Book of Specialisation für dauerhaft +2 Weapon Set Passive Skill Points.",
        "Optional · Defeat Mighty Silverfist and use the Book of Specialisation for a permanent +2 weapon set passive skill points.",
        check="route:a3-jungle-silverfist",
    )
    if any(checked.get(key) for key in (MATLAN_LEVER, IDOL_TAKEN, IDOL_TURNED_IN, ALVA_AT_KOPEC)):
        return silverfist, RESUME_WAYPOINT
    if checked.get(CORE_TAKEN) or checked.get(CORE_PLACED):
        return (
            step("Setze den großen Seelenkern am Steinaltar ein.",
                 "Setze den Large Soul Core am Stone Altar ein.",
                 "Use the Large Soul Core at the Stone Altar.", check=CORE_PLACED, blocks_exit=True),
            MATLAN,
        )
    if last == "matlan waterways":
        return (step("Ist der Durchgang am Steinaltar offen, geh zurück zum Kanalhebel oder nach dem Hebel zu Alva ins Lager.",
                     "Ist der Durchgang am Stone Altar offen, geh zurück zum Kanalhebel oder nach dem Hebel zu Alva ins Lager.",
                     "If the Stone Altar passage is open, return to the canal lever. If you already pulled it, go to Alva in camp.",
                     leaves_area=True),)
    if last == "jiquani's sanctum" or checked.get("boss:zicoatl"):
        return (step("Hast du den großen Seelenkern? Setze ihn am Steinaltar ein und geh in die Matlan-Wasserwege. Wenn er fehlt, prüfe Jiquanis Heiligtum.",
                     "Hast du den Large Soul Core? Setze ihn am Stone Altar ein und geh in die Matlan Waterways. Wenn er fehlt, prüfe Jiquani’s Sanctum.",
                     "If you have the Large Soul Core, use it at the Stone Altar and enter the Matlan Waterways. If it is missing, check Jiquani’s Sanctum.",
                     check=CORE_PLACED),)
    if (checked.get(POISON_TAKEN) or checked.get(POISON_TURNED_IN)
            or checked.get("route:a3-venom-servi") or last == "venom crypts"):
        return silverfist, step("Such den Übergang ins Verseuchte Brachland. Der Kundschafter am Lager kann den Ausgang aufdecken.",
                                "Such den Übergang nach Infested Barrens. Der Kundschafter am Lager kann den Ausgang aufdecken.",
                                "Find the exit to Infested Barrens. The explorer at the camp can reveal it.", to="Infested Barrens")
    return (
        silverfist,
        step("Weiter geht’s ins Verseuchte Brachland. Für Servis dauerhaften Bonus kannst du zuerst in die Giftgrüfte nahe dem Wegpunkt.",
             "Weiter geht’s nach Infested Barrens. Für Servis permanenten Bonus kannst du zuerst in die Venom Crypts nahe dem Waypoint.",
             "Continue to Infested Barrens, or visit the Venom Crypts near the Waypoint first for Servi's permanent bonus.",
             to="Infested Barrens"),
    )


def _barrens_steps(checked, _recent):
    route = (
        step("Sichere Alvas Wegpunkt und ruf sie herbei, wenn der Questmarker aktiv ist.",
             "Sichere Alvas Waypoint und ruf sie herbei, wenn der Questmarker aktiv ist.",
             "Activate Alva’s Waypoint and summon her if the quest marker is active.", check="route:a3-infested-alva"),
        WETLANDS,
    )
    if not checked.get(REFUGE_REWARD) and all(checked.get(key) for key in A3_RUNESTONES):
        route = (route[0], step("Optional · Öffne mit den drei registrierten Runensteinen die versiegelte Tür zur Mystischen Zuflucht. Für die Kampagne geht’s in die Feuchtlande der Chimären.",
                                "Optional · Öffne mit den drei registrierten Runensteinen die versiegelte Tür zur Mystic Refuge. Für die Kampagne geht’s in die Chimeral Wetlands.",
                                "Optional · Open the sealed door to Mystic Refuge with the three registered Runestones. Continue to Chimeral Wetlands for the campaign.",
                                to=WETLANDS.destination))
    return route


def _wetlands_steps(checked, recent):
    xyclucian = step(
        "Besiege Xyclucian und heb die Chimäreninschrift des Ultimatums auf. Du kannst seine Säulen zerstören.",
        "Besiege Xyclucian und heb das Chimeral Inscribed Ultimatum auf. Du kannst seine Säulen zerstören.",
        "Defeat Xyclucian and take the Chimeral Inscribed Ultimatum. You can destroy the pillars he perches on.",
        check="boss:xyclucian",
    )
    if checked.get(CHAOS_REWARD) or checked.get(CHAOS_ENTRY) or (recent and recent[-1] == "temple of chaos"):
        return xyclucian, MACHINARIUM
    return xyclucian, step(
        "Hinter der Arena geht’s zu Jiquanis Machinarium. Im Tempel des Chaos kannst du vorher den Wegpunkt sichern oder mit dem Ultimatum die Prüfung versuchen.",
        "Für die Kampagne nimm den Ausgang hinter der Arena zum Machinarium. Beim Temple of Chaos kannst du vorher den Waypoint sichern oder mit dem Ultimatum die Prüfung versuchen.",
        "For the campaign, take the exit behind the arena to the Machinarium. You can visit the Temple of Chaos first for its Waypoint or use the Ultimatum to attempt the trial.",
        to=MACHINARIUM.destination,
    )


def _chaos_temple_steps(checked, _recent):
    if checked.get(CHAOS_REWARD):
        return (RESUME_WAYPOINT,)
    return (
        step("Sichere den Wegpunkt am Eingang. So kannst du später für die Prüfung zurückkehren.",
             "Sichere den Waypoint am Eingang. So kannst du später für die Trial of Chaos zurückkehren.",
             "Activate the Waypoint at the entrance so you can return for the trial.", check="run:a3-chaos-temple-waypoint"),
        step("Wenn du Xyclucians Ultimatum hast und bereit bist, setze es an der Opferstelle für die Prüfung des Chaos ein.",
             "Wenn du Xyclucians Ultimatum hast und bereit bist, setze es an der Opferstelle für die Trial of Chaos ein.",
             "If you have Xyclucian’s Ultimatum and are ready, use it at the altar to enter the Trial of Chaos.", check=CHAOS_ENTRY),
        step("Nach einem gescheiterten Questlauf frag den Prüfungsmeister nach Ersatz. Sonst setze die Kampagne über den Wegpunkt fort.",
             "Nach einem gescheiterten Questlauf frag den Prüfungsmeister nach Ersatz. Sonst setze die Kampagne über den Waypoint fort.",
             "After a failed quest attempt, ask the Trialmaster for a replacement. Otherwise, continue the campaign via the Waypoint."),
    )


def _matlan_steps(checked, _recent):
    bog_reward = checked.get(BOG_REWARD)
    lever = step("Folge den Druckplatten zum Ende der Kanäle. Betätige dort den großen Kanalhebel, wenn er einen Questmarker hat.",
                 "Folge den Druckplatten zum Ende der Kanäle. Betätige dort den großen Kanalhebel, wenn er einen Questmarker hat.",
                 "Follow the pressure plates to the end of the canals. Pull the large canal lever when it has a quest marker.",
                 check=MATLAN_LEVER, blocks_exit=bool(bog_reward))
    if bog_reward:
        return lever, TOWN
    if not checked.get(MATLAN_LEVER):
        return lever, step("Optional · Bieg unterwegs ins Azak-Moor ab. Ignagduks Belohnung gibt dauerhaft +30 Wille.",
                           "Optional · Bieg unterwegs zum Azak Bog ab. Ignagduks Belohnung gibt dauerhaft +30 Spirit.",
                           "Optional · Take the side path into the Azak Bog for Ignagduk's permanent +30 Spirit reward.",
                           leaves_area=True)
    return lever, step("Für die Kampagne geht es zurück ins Zikkurat-Lager. Das Azak-Moor bleibt als Abstecher für den dauerhaften Wille-Bonus offen.",
                       "Für die Kampagne geht es zurück ins Ziggurat Encampment. Der Azak Bog bleibt als Abstecher für den permanenten Spirit-Bonus offen.",
                       "Return to Ziggurat Encampment to continue the campaign. Azak Bog remains available as a detour for the permanent Spirit bonus.",
                       to=TOWN.destination)


def _bog_steps(checked, _recent):
    reward = step(
        "Besiege Ignagduk und benutze den Gemmenbefallenen Schädel für dauerhaft +30 Wille. Nimm Gemme und Geisterspeer mit.",
        "Besiege Ignagduk und benutze den Gemrot Skull für dauerhaft +30 Spirit. Nimm die Uncut Spirit Gem und den Ghastly Spear mit.",
        "Defeat Ignagduk and use the Gemrot Skull for a permanent +30 Spirit. Take the Uncut Spirit Gem and Ghastly Spear.",
        check=BOG_REWARD, blocks_exit=True,
    )
    if checked.get("run:a3-town-spear"):
        return reward, RESUME_WAYPOINT
    return reward, step(
        "Für Servis Belohnung kehr ins Zikkurat-Lager zurück. Die Kampagne kannst du über den Wegpunkt fortsetzen.",
        "Für Servis Belohnung kehr ins Ziggurat Encampment zurück. Die Kampagne kannst du über den Waypoint fortsetzen.",
        "Return to Ziggurat Encampment for Servi's reward, or use the Waypoint to resume the campaign.",
        to=TOWN.destination,
    )


def _drowned_steps(checked, recent):
    vault_done = any(checked.get(key) for key in ("boss:mektul", VAULT_REWARD, "run:a3-town-reforge"))
    if checked.get(IDOL_TAKEN) and not checked.get(IDOL_TURNED_IN):
        if vault_done:
            return (TOWN,)
        return (step("Kehre ins Zikkurat-Lager zurück. Optional kannst du vorher ins Geschmolzene Gewölbe abbiegen.",
                     "Kehre ins Ziggurat Encampment zurück. Optional kannst du vorher ins Molten Vault abbiegen.",
                     "Return to Ziggurat Encampment. You can detour into the Molten Vault first.",
                     to=TOWN.destination),)
    if checked.get(IDOL_TURNED_IN):
        if vault_done:
            return (RESUME_WAYPOINT,)
        return (step("Optional · Such den Abzweig zum Geschmolzenen Gewölbe für die Schmiedemeister-Werkbank oder setze die Kampagne über den Wegpunkt fort.",
                     "Optional · Such den Abzweig zum Molten Vault für die Forgemaster's Bench oder setze die Kampagne über den Waypoint fort.",
                     "Optional · Find the Molten Vault branch to unlock the Forgemaster's Bench, or resume the campaign via the Waypoint.",
                     leaves_area=True),)
    if not vault_done:
        if recent and recent[-1] == "molten vault":
            return (step("Geh auf der Hauptstraße weiter zum Gipfel des Unflats. Wenn du Mektul noch bekämpfen willst, kannst du zum Gewölbe zurückkehren.",
                         "Geh auf der Hauptstraße weiter nach Apex of Filth. Wenn du Mektul noch bekämpfen willst, kannst du ins Molten Vault zurückkehren.",
                         "Continue along the main road to Apex of Filth. You can return to the Molten Vault if you still want to fight Mektul.",
                         to="Apex of Filth"),)
        return (step("Folge der Hauptstraße und such nach dem Gipfel des Unflats für den Tempeltür-Götzen. Für die Schmiedemeister-Werkbank kannst du ins Geschmolzene Gewölbe abbiegen.",
                     "Folge der Hauptstraße und such nach Apex of Filth für das Temple Door Idol. Für die Forgemaster's Bench kannst du ins Molten Vault abbiegen.",
                     "Follow the main road to look for Apex of Filth and the Temple Door Idol. You can detour into the Molten Vault for the Forgemaster's Bench.",
                     to="Apex of Filth"),)
    return (step("Folge der gepflasterten Straße über die Brücke. Such am Engpass in den Seitenstraßen nach dem Gipfel des Unflats.",
                 "Folge der gepflasterten Straße über die Brücke. Such am Engpass in den Seitenstraßen nach Apex of Filth.",
                 "Follow the paved road across the bridge, then check the side streets near the bottleneck for Apex of Filth.",
                 to="Apex of Filth"),)


def _past_town_steps(checked, recent):
    if checked.get(DORYANI_DIALOGUE) or checked.get(TOWN_FINALE.check):
        return TOWN_FINALE, KINGSMARCH
    if recent and recent[-1] in {"aggorat", "black chambers"}:
        return (RESUME_WAYPOINT,)
    if checked.get("boss:viper") or checked.get(HEART_USED) or checked.get("route:a3-utzaal-main"):
        return (step("Wenn dein Wegpunkt in Aggorat freigeschaltet ist, reise dorthin. Sonst nimm unten den Ausgang nach Utzaal.",
                     "Wenn dein Waypoint in Aggorat freigeschaltet ist, reise dorthin. Sonst nimm unten den Ausgang nach Utzaal.",
                     "If you unlocked the Waypoint in Aggorat, travel there. Otherwise, take the lower exit to Utzaal.",
                     leaves_area=True),)
    return (UTZAAL,)


BRANCH_STEPS = {
    "ziggurat encampment": _town_steps,
    "jungle ruins": _jungle_steps,
    "infested barrens": _barrens_steps,
    "chimeral wetlands": _wetlands_steps,
    "temple of chaos": _chaos_temple_steps,
    "matlan waterways": _matlan_steps,
    "azak bog": _bog_steps,
    "drowned city": _drowned_steps,
    "ziggurat encampment (past)": _past_town_steps,
}
ACT_THREE_ZONES = set(AREA_STEPS) | set(BRANCH_STEPS)
BEACON_ZONES = {"jungle ruins", "venom crypts", "infested barrens", "chimeral wetlands", "jiquani's sanctum", "matlan waterways"}


def act_three_steps(zone, checked, recent):
    if any(checked.get(key) for key in FINISHED_DETOURS.get(zone, ())):
        return (RESUME_WAYPOINT,)
    branch = BRANCH_STEPS.get(zone)
    steps = branch(checked, recent) if branch else AREA_STEPS.get(zone, ())
    if zone == "utzaal" and checked.get(HEART_USED):
        steps = tuple(item for item in steps if item.check != HEART_TAKEN)
    if zone == "aggorat" and checked.get(DORYANI_DIALOGUE):
        steps = (*steps[:-1], RESUME_WAYPOINT)
    milestone = next((key for key in RESUME_MILESTONES.get(zone, ()) if checked.get(key)), None)
    if milestone:
        steps = steps[next(index for index, item in enumerate(steps) if item.check == milestone):]
    if (zone in BEACON_ZONES and steps[-1].leaves_area
            and "vaal ruins" not in recent and not checked.get("route:a3-vaal-ruins")
            and all(checked.get(key) for key in A3_BEACONS)):
        choices = (f"{route} {portal}" for route, portal in zip(steps[-1].text, VAAL_PORTAL_HINTS))
        return (*steps[:-1], step(*choices, to=steps[-1].destination, leaves_area=True))
    return steps
