"""Denver subcultures ("scenes"): 77 tags matched against each event, stored in the event_scenes table.

Each scene has a keyword pattern matched against the title + venue (+ the start of the description, unless the
words are too ambiguous outside a title), and optionally a pattern of venues that are that scene's home.
The /api/scenes endpoint turns this into a coverage report: which scenes the scraped sources reach, and which
they miss entirely.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Scene:
    key: str
    label: str
    group: str
    pattern: str
    venues: str = ""          # venues that are this scene's home turf
    title_only: bool = False  # words too ambiguous to trust in a description ("house", "metal", "bass")


MUSIC, FANDOM, NIGHT, IDENTITY, CRAFT, SPIRIT, OUTDOOR, OTHER = (
    "Music scenes", "Fandom & geek", "Nightlife & performance", "Identity & community", "Craft, art & maker",
    "Spiritual & alternative", "Outdoor & sport", "Other")

SCENES: list[Scene] = [
    # ---- music scenes
    Scene("jamband", "Jam band / Deadhead", MUSIC,
          r"\b(grateful dead|deadhead|dead (tribute|&|and)|phish|jam ?band|string cheese|widespread panic|allman|"
          r"jerry garcia|goose\b|umphrey|moe\.|lotus\b|twiddle|jgb\b|deadphish|dark star)", title_only=True),
    Scene("bass", "Bass music / dubstep", MUSIC, r"\b(dubstep|riddim|bass music|bass bingo|bass temple|wobble|"
          r"r&bass|bassnectar|excision|subtronics|\bbass\b.*\b(night|showcase|tour)|shift ft)", title_only=True),
    Scene("techno", "Techno", MUSIC, r"\b(techno|minimal|hard techno|acid techno|berlin)\b", title_only=True),
    Scene("house", "House", MUSIC, r"\b(house music|deep house|tech house|afro ?house|soulful house|disco house|"
          r"house (night|dj)|su casa|(progressive|bass|electro|funky|french|acid|melodic|chicago) house)\b", title_only=True),
    Scene("dnb", "Drum & bass / jungle", MUSIC, r"\b(drum ?(&|and|n'?) ?bass|d&b|dnb|jungle (night|music|party)|liquid dnb)\b"),
    Scene("psytrance", "Psytrance", MUSIC, r"\b(psytrance|psy-?trance|goa trance|psychedelic trance|trance)\b",
          title_only=True),
    Scene("rave", "Rave / PLUR", MUSIC, r"\b(rave|raver|plur|kandi|warehouse party|all night long|afters\b|after ?hours (party|rave))\b",
          title_only=True),
    Scene("goth", "Goth / darkwave", MUSIC, r"\b(goth(ic)? (night|dj|dance|party)|goth\b|darkwave|deathrock|requiem|"
          r"coldwave|witch ?house|siouxsie|the cure tribute|bauhaus)\b"),
    Scene("postpunk", "Post-punk", MUSIC, r"\b(post-?punk|new wave night|joy division|new order tribute)\b"),
    Scene("industrial", "Industrial / EBM", MUSIC, r"\b(industrial (night|music|dance)|\bebm\b|aggrotech|"
          r"nine inch nails tribute|ministry tribute|industrial(?=\s*(?:,|$)))"),
    Scene("punk", "Punk", MUSIC, r"\b((?<!daft )punk|oi!|crust punk|anarcho|ska-?punk|pop-?punk)\b", title_only=True),
    Scene("hardcore", "Hardcore", MUSIC, r"\b(hardcore|beatdown|metalcore|powerviolence|all out war)\b", title_only=True),
    Scene("metal", "Metal", MUSIC, r"\b(metal(?! (shop|lathe|mill|working|art|clay))|doom|sludge|black metal|death metal|"
          r"thrash|deathcore|grindcore|decibel|headbang)\b", title_only=True),
    Scene("emo", "Emo / pop-punk", MUSIC, r"\b(emo\b|emo nite|pop-?punk|myspace|dear diary|warped tour)\b"),
    Scene("shoegaze", "Shoegaze / dream pop", MUSIC, r"\b(shoegaze|dream ?pop|slowcore|my bloody valentine)\b"),
    Scene("noise", "Noise / experimental", MUSIC, r"\b(noise (show|night|music)|experimental (music|sound)|improvised music|"
          r"avant[- ]garde|drone (music|night)|itchy-?o|modular synth|sound art)\b"),
    Scene("diy", "DIY house-show scene", MUSIC, r"\b(diy (show|venue|space)|house show|basement show|all ages diy)\b",
          venues=r"seventh circle|rhinoceropolis|glob\b|mutiny information|the weird|vinyl me|mercury cafe"),
    Scene("hiphop", "Hip-hop / underground rap", MUSIC, r"\b(hip-?hop|rap\b|rapper|cypher|mc battle|boom bap|"
          r"underground rap|freestyle (rap|battle)|beat battle|lyricist)\b", title_only=True),
    Scene("bluegrass", "Bluegrass / newgrass", MUSIC, r"\b(bluegrass(?! lounge)|newgrass|partygrass|banjo|string band|"
          r"picking circle|pickin)\b"),
    Scene("americana", "Americana / alt-country", MUSIC, r"\b(americana|alt-?country|outlaw country|honky ?tonk|"
          r"two-?step|line danc\w*|country night)\b"),
    Scene("jazz", "Jazz", MUSIC, r"\b(jazz|bebop|big band|jam session)\b", venues=r"dazzle|nocturne|bar 404|"
          r"la rumba|five points jazz|jazz@"),
    Scene("swing", "Swing / Lindy hop", MUSIC, r"\b(swing (dance|night|dancing)|lindy|lindy hop|balboa|blues danc\w*|"
          r"west coast swing)\b"),
    Scene("latin", "Salsa / bachata", MUSIC, r"\b(salsa|bachata|merengue|kizomba|zouk|cumbia|latin night|reggaeton)\b",
          title_only=True),
    Scene("regional_mexican", "Regional Mexican / banda", MUSIC, r"\b(banda|norte[nñ]o|corridos?|mariachi|"
          r"regional mexicano|tigres del norte)\b", title_only=True),
    Scene("reggae", "Reggae / sound system", MUSIC, r"\b(reggae|dancehall|dub (night|reggae)|dub(?=\s*(?:,|$))|sound ?system|roots rock)\b", title_only=True),
    Scene("vinyl", "Vinyl collectors / record diggers", MUSIC, r"\b(record (fair|swap|show|store day)|vinyl (night|swap|"
          r"market|listening)|crate digg\w*|listening party|record release)\b"),
    Scene("djs", "DJ / turntablism", MUSIC, r"\b(open decks|scratch|turntabl\w*|dj battle|dj workshop|beat ?match\w*|"
          r"vinyl only|b2b)\b", title_only=True),

    # ---- fandom & geek
    Scene("anime", "Anime / manga", FANDOM, r"\b(anime|manga|otaku|nan desu kan|ghibli|crunchyroll|one piece|naruto|"
          r"dragon ?ball|demon slayer|jujutsu|evangelion|gundam)\b"),
    Scene("cosplay", "Cosplay", FANDOM, r"\b(cosplay\w*|costume contest|masquerade)\b"),
    Scene("scifi", "Sci-fi / fantasy fandom", FANDOM, r"\b(sci-?fi|science fiction|speculative fiction|fantasy (book|"
          r"author|fiction)|star wars|star trek|doctor who|tolkien|lord of the rings|dune\b|milehicon|worldcon)\b"),
    Scene("comics", "Comic books", FANDOM, r"\b(comic[- ]?con|comic books?|comic shop|graphic novels?|fan expo|marvel|dc comics|"
          r"free comic book day|making comics)\b", title_only=True),
    Scene("furry", "Furries", FANDOM, r"\b(furry (con|convention|meet\w*|community|night)|furries|furcon|fursuit\w*|denfur)\b"),
    Scene("ttrpg", "Tabletop RPG / D&D", FANDOM, r"\b(dungeons|d ?& ?d\b|ttrpg|tabletop rpg|rpg\b|pathfinder|"
          r"call of cthulhu|critical role|one-?shot|game master)\b"),
    Scene("boardgames", "Board games", FANDOM, r"\b(board ?games?|game night|tabletop (game|night)|catan|"
          r"meeple|mahjong)\b"),
    Scene("tcg", "Magic / trading card games", FANDOM, r"\b(magic: the gathering|\bmtg\b|commander night|draft night|"
          r"pok[eé]mon tcg|yu-?gi-?oh|lorcana|trading card|tcg)\b"),
    Scene("miniatures", "Warhammer / miniatures", FANDOM, r"\b(warhammer|40k|miniature painting|mini painting|"
          r"wargam\w*|kill team)\b"),
    Scene("retrogaming", "Retro gaming / arcade", FANDOM, r"\b(retro gam\w*|arcade|pinball|n64|nintendo|sega|"
          r"8-?bit|chiptune)\b"),
    Scene("esports", "Esports / fighting games", FANDOM, r"\b(esports?|e-sports|smash bros|street fighter|tekken|"
          r"fgc\b|tournament.*(gam|smash)|lan party|valorant|league of legends|fortnite|sf ?(6|mondays)|"
          r"losers? bracket|fighting games?|guilty gear|mortal kombat)\b"),
    Scene("larp", "LARP", FANDOM, r"\b(larp\w*|live[- ]action role|boffer|foam (sword|combat)|belegarth|amtgard|dagorhir)\b"),
    Scene("steampunk", "Steampunk", FANDOM, r"\b(steampunk|victorian (ball|costume)|clockwork)\b"),
    Scene("renfaire", "Renaissance faire / medieval", FANDOM, r"\b(renaissance (faire|festival)|ren ?faire|medieval|"
          r"jousting|sca\b|society for creative anachronism|barony of \w+|kingdom of the outlands|crown tournament|"
          r"armou?red combat|rapier (practice|combat)|hema\b|historical (european martial arts|fencing)|"
          r"boar'?s head (feast|banquet))\b"),
    Scene("horror", "Horror fandom", FANDOM, r"\b(horror|haunted|creature feature|slasher|zombie|scream (fest|night)|"
          r"spooky|cryptid)\b", title_only=True),
    Scene("kpop", "K-pop", FANDOM, r"\b(k-?pop|kpop|bts\b|blackpink|stray kids|enhypen|k-?drama|korean pop)\b", title_only=True),

    # ---- nightlife & performance
    Scene("drag", "Drag", NIGHT, r"\b(drag (queen|king|show|brunch|bingo|race|storytime|santa|night)|\bdrag\b|"
          r"rupaul)\b"),
    Scene("burlesque", "Burlesque", NIGHT, r"\b(burlesque|boylesque|nerdlesque)\b"),
    Scene("circus", "Cabaret / circus / aerial", NIGHT, r"\b(cabaret|circus|aerial|acrobat\w*|cirque|sideshow|"
          r"vaudeville|variety show|fire (spinning|dancing|show))\b"),
    Scene("comedy", "Comedy / open mic", NIGHT, r"\b(comedy|comedian|stand[- ]?up|improv|open mic comedy|roast)\b",
          venues=r"comedy works|improv|comedy lounge|rise comedy|comedy underground|bovine|clocktower"),
    Scene("poetry", "Slam poetry / spoken word", NIGHT, r"\b(slam poetry|poetry slam|spoken word|poetry (night|reading|"
          r"open mic)|poets?\b|lit(erary)? reading)\b"),
    Scene("karaoke", "Karaoke", NIGHT, r"\b(karaoke)\b"),
    Scene("pole", "Pole dance / fitness", NIGHT, r"\b(pole (dance|dancing|fitness|class|showcase)|exotic dance class|"
          r"heels class)\b"),

    # ---- identity & community
    Scene("queer", "LGBTQ+ / queer nightlife", IDENTITY, r"\b(lgbtq\+?|queer|gay\b|lesbian|trans\b|transgender|"
          r"nonbinary|pride\b|sapphic|bi\+|two-?spirit)\b", venues=r"lion'?s lair|x bar|charlie'?s|tracks\b|"
          r"blush ?& ?blu|denver eagle|wild card"),
    Scene("kink", "Leather / kink / BDSM", IDENTITY, r"\b(kink\w*|fetish|leather (night|community|bar)|bdsm|shibari|"
          r"rope (bondage|jam)|kink munch|dungeon party)\b", venues=r"denver eagle"),
    Scene("poly", "Polyamory / ENM", IDENTITY, r"\b(polyamor\w*|poly (meetup|social|community)|ethical non-?monogamy|"
          r"\benm\b|swinger)\b"),
    Scene("chicano", "Chicano / lowrider culture", IDENTITY, r"\b(chicano|chicana|chicanx|lowrider|low rider|"
          r"aztlan|d[ií]a de (los )?muertos|cruise night|la raza)\b"),
    Scene("blackarts", "Afrofuturism / Black arts", IDENTITY, r"\b(afrofutur\w*|black (arts|artists|history|"
          r"excellence|owned|joy)|juneteenth|kwanzaa|afrobeats?|amapiano)\b"),
    Scene("indigenous", "Indigenous / powwow", IDENTITY, r"\b(powwow|pow wow|indigenous|native american|"
          r"first nations|lakota|navajo(?! st)|native (art|artists|market|film)|ute (tribe|nation))\b"),

    # ---- craft, art & maker
    Scene("tattoo", "Tattoo", CRAFT, r"\b(tattoo\w*|flash day|ink (fest|expo))\b", title_only=True),
    Scene("streetart", "Street art / graffiti", CRAFT, r"\b(street art|graffiti|mural (fest|tour|crawl|festival)|"
          r"crush walls|spray paint)\b"),
    Scene("maker", "Makerspaces / hackers", CRAFT, r"\b(makerspace|maker (faire|night|space)|hackerspace|hack night|"
          r"hackathon|soldering|3d print\w*|laser cut\w*|cnc\b|arduino|raspberry pi|metal shop|woodshop|"
          r"metal (lathe|mill))\b"),
    Scene("zines", "Zine makers", CRAFT, r"\b(zines?|zine fest|small press|risograph|riso print\w*|self-?publish\w*)\b"),
    Scene("fiber", "Fiber arts / knitting", CRAFT, r"\b(knit\w*|crochet\w*|fiber arts?|stitch(ing)? (club|n|and)|"
          r"embroider\w*|quilt\w*|weaving|yarn)\b"),
    Scene("ceramics", "Ceramics / pottery", CRAFT, r"\b(ceramics?|pottery|wheel throwing|clay (class|studio|night)|"
          r"raku|glaz(e|ing))\b"),

    # ---- spiritual & alternative
    Scene("witchy", "Witchcraft / paganism", SPIRIT, r"\b(witch\w*|pagan|wicca\w*|occult|solstice ritual|"
          r"yule (ritual|celebration)|samhain|moon circle|full moon (ritual|circle|ceremony)|new moon (ritual|circle))\b",
          title_only=True),
    Scene("tarot", "Tarot / astrology", SPIRIT, r"\b(tarot|astrolog\w*|oracle (card|reading)s?|birth chart|psychic|"
          r"medium(ship)?|numerology)\b"),
    Scene("psychedelic", "Psychedelic community", SPIRIT, r"\b(psychedelic(?! furs)|psilocybin|mushroom (integration|ceremony)|"
          r"integration circle|entheogen\w*|ayahuasca|maps psychedelic|plant medicine)\b", title_only=True),
    Scene("cannabis", "Cannabis culture", SPIRIT, r"\b(cannabis|420\b|4/20|weed|marijuana|dispensary|bud and|"
          r"puff,? pass|joint rolling|thc|cbd)\b"),
    Scene("ecstatic", "Breathwork / sound healing / ecstatic dance", SPIRIT, r"\b(ecstatic dance|breathwork|"
          r"sound (bath|healing|journey)|cacao ceremony|conscious (dance|movement)|5 ?rhythms|kirtan|gong bath)\b"),

    # ---- outdoor & sport
    Scene("skate", "Skateboarding", OUTDOOR, r"\b(skateboard\w*|skate ?park|skate (jam|contest|session|night)s?|roller skat\w*|roller disco|"
          r"quad skat\w*|mcgregor skate)\b"),
    Scene("bmx", "BMX", OUTDOOR, r"\b(bmx|dirt jump\w*|pump track)\b"),
    Scene("climbing", "Climbing / bouldering", OUTDOOR, r"\b(climb\w*|boulder(ing)? (comp|session|night|league)|"
          r"bouldering|crag|belay)\b", venues=r"movement climbing|earth treks|the spot|vertical world|"
          r"denver bouldering club"),
    Scene("bikes", "Bike culture (fixed gear, Critical Mass, alleycats)", OUTDOOR, r"\b(critical mass|alley ?cat|"
          r"fixed gear|fixie|bike (party|ride|night|swap|polo)|group ride|cyclists?|cycling (club|social)|"
          r"bike kitchen|cranksgiving)\b"),
    Scene("vanlife", "Van life / overlanding", OUTDOOR, r"\b(van ?life|den ?van( club)?|overlanding|overland (expo|meet\w*)|camper van|off-?road (meet|rally)|"
          r"4x4 (meet|club))\b"),
    Scene("discgolf", "Disc golf", OUTDOOR, r"\b(disc golf|frisbee golf|frolf|ultimate frisbee)\b"),
    Scene("derby", "Roller derby", OUTDOOR, r"\b(roller derby|derby (bout|double ?header|night))\b"),

    # ---- other
    Scene("carmeets", "Car meets / tuner / JDM", OTHER, r"\b(car meet|cars (and|&) coffee|cars & caffeine|jdm|tuner|"
          r"auto show|car show|drifting|track day|euro (car|meet))\b", title_only=True),
    Scene("craftbeer", "Craft beer nerds", OTHER, r"\b(beer (fest\w*|release|dinner|tasting|week)|tap takeover|"
          r"firkin|cask night|homebrew\w*|barrel-?aged|ipa release|brewer'?s night)\b", title_only=True),
    Scene("urbex", "Urban exploration / hidden history", OTHER, r"\b(urban explor\w*|urbex|underground tour|"
          r"tunnel tour|abandoned|ghost tours?|haunted (bus |pub |walking )?(tours?|walk|crawl|history)|hidden denver|"
          r"secret (tour|history)|walking tours?|history (walk|tour)s?|historic(al)? (walk|tour)s?)\b"),
]
assert len(SCENES) == 77, len(SCENES)
assert len({s.key for s in SCENES}) == 77

_COMPILED = [(s, re.compile(s.pattern, re.I), re.compile(s.venues, re.I) if s.venues else None) for s in SCENES]


def scenes_for(title: str, venue: str = "", description: str = "", tags: str = "") -> list[str]:
    """tags: the source's own genre / topic labels (19hz genres, Eventbrite subcategories) — as strong as the title."""
    head = f"{title} | {venue} | {tags}"
    desc = (description or "")[:600]
    out = []
    for s, rx, vrx in _COMPILED:
        if rx.search(head) or (not s.title_only and rx.search(desc)) or (vrx and vrx.search(venue or "")):
            out.append(s.key)
    return out


SCHEMA = """
CREATE TABLE IF NOT EXISTS event_scenes (id TEXT NOT NULL, scene TEXT NOT NULL, PRIMARY KEY (id, scene));
CREATE INDEX IF NOT EXISTS event_scenes_scene ON event_scenes (scene);
"""


def rebuild(con: sqlite3.Connection) -> int:
    """Re-tag every event in the events table. Returns the number of (event, scene) pairs."""
    con.executescript(SCHEMA)
    con.execute("DELETE FROM event_scenes")
    rows = []
    for eid, title, venue, desc, tags in con.execute("SELECT id, title, venue, description, tags FROM events"):
        tag_text = ", ".join(json.loads(tags or "[]")) if tags else ""
        for k in scenes_for(title or "", venue or "", desc or "", tag_text):
            rows.append((eid, k))
    con.executemany("INSERT OR IGNORE INTO event_scenes VALUES (?, ?)", rows)
    con.commit()
    return len(rows)
