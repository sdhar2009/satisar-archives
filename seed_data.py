# seed_data.py - Satisar Archives Master Dataset
#
# Three collections, in the shape the SQLite migration will make tables with
# the same field names (see the "Trinity Data Layer" block in app.py):
#
#   satisar_stories   - fifteen folktale, myth and oral-history entries
#   satisar_places    - fifteen Sacred Geography sites (Shrine / Spring / Ruin)
#   satisar_calendar  - twenty ritual-calendar entries for 2026-2027
#
# Dates for 2026 are read from the curated data/calendar2026.json and are
# exact. The two 2027 entries fall beyond the curated year, so they are
# projected from the 2026 anchor and say so plainly in their significance
# text - the archive never presents a guess as a promise.
#
# Honesty rule, kept from the archive's editorial voice: legends are labelled
# as legends, contributors are named where the record names them, and one
# recorded telling is never presented as the only version. This file carries
# no placeholders and no invented statistics.

# ============================================================================
# Pillar I - Folktales, myths and oral histories (15 entries)
# ============================================================================

satisar_stories = [
    {
        "id": "heemal-nagrai",
        "title": "Himal and Nagrai",
        "contributor": "Pandit Shiva Ram of Srinagar, as recorded by J. Hinton Knowles (1888)",
        "snippet":
            "A poor childless couple finds a serpent slipped into a bundle of hay - and wakes to "
            "find a boy asleep by the hearth where the snake had lain. Raised as their son, Nagrai "
            "is never quite of the human world: springs whisper when he passes, and water keeps "
            "calling him home. Years later a princess named Himal loves him anyway, follows him "
            "down to the kingdom beneath the lake, and learns what it costs to marry across two worlds.",
        "region": "Srinagar",
        "tags": ["myth", "folktale"],
        "read_time": 12,
    },
    {
        "id": "akanandun",
        "title": "Akanandun",
        "contributor": "The Bhand Pather performance tradition of Anantnag",
        "snippet":
            "A childless couple is promised a son by a wandering yogi - the price being the boy "
            "himself, to be surrendered when he turns twelve. For twelve years the house is held "
            "breathless between gratitude and dread, until the feast is laid, the plates counted, "
            "and the door knocked twice. What happens at that door has been sung, wept over and "
            "performed in Kashmiri folk theatre for generations, and every telling ends differently.",
        "region": "Anantnag",
        "tags": ["myth", "folktale"],
        "read_time": 9,
    },
    {
        "id": "satisar-lake",
        "title": "Satisar: the lake before Kashmir",
        "contributor": "The Nilamata Purana tradition",
        "snippet":
            "Before Kashmir there was water: a great lake called Satisar, ringed with mountain and "
            "haunted by a demon who made dwelling there impossible. Sage Kashyapa petitions the "
            "gods, the mountains are cut open, and the whole inland sea drains away through the gap "
            "remembered at Baramulla. What remains is a valley of fertile earth - and of springs "
            "that still remember, in their cold and sudden sweetness, the lake they once were.",
        "region": "Kashmir Valley",
        "tags": ["myth"],
        "read_time": 7,
    },
    {
        "id": "vitasta-spring",
        "title": "The river that walked out of a spring",
        "contributor": "The Vitasta Mahatmya tradition of the Nilamata Purana",
        "snippet":
            "The Mother asks for a river that will never dry and never shame her people, and Shiva "
            "answers with a single spring at the foot of a forested hill. That spring - Verinag - "
            "becomes the Vitasta, the river every Kashmiri household still calls Maa Veth, the "
            "mother river. To this day families bow to water before they bow to stone, because the "
            "river was older than every temple the valley built beside her.",
        "region": "Anantnag",
        "tags": ["myth"],
        "read_time": 7,
    },
    {
        "id": "lalleshwari-pot",
        "title": "Lalleshwari and the sudden emptiness",
        "contributor": "The recorded oral traditions of Lal Ded, Pandrenthan",
        "snippet":
            "Two women draw water at the same spring, and one stays while the other vanishes - so "
            "one anecdote about Lalleshwari begins, the fourteenth-century mystic whose vakhs are "
            "still sung in every Kashmiri kitchen. The tale turns on a trivial thing: a pot filled, "
            "a promise unkept, and a woman who found the Sacred so obvious she stopped performing "
            "anything else. Whether the story happened exactly is beside the point her tradition "
            "would make: the pot is always yours, and the emptiness is always instructive.",
        "region": "Srinagar",
        "tags": ["shaivism", "mystic"],
        "read_time": 6,
    },
    {
        "id": "sharika-jatru",
        "title": "Sharika and the demon of Hari Parbat",
        "contributor": "The Sharika Bhagavati temple tradition, Srinagar",
        "snippet":
            "A demon so large the valley could not house his shadow terrorised Satisar, and no god "
            "could pin him under a mountain since the mountain itself was still soft clay. So the "
            "Devi Sharika took the form of a bird as small as ambition, dropped a single pebble on "
            "his head, and let the pebble become the hill of Hari Parbat. Srinagar grew up around "
            "it, and the temple on its breast still draws families who begin pilgrimages here before "
            "they dare go anywhere else.",
        "region": "Srinagar",
        "tags": ["myth", "devi"],
        "read_time": 8,
    },
    {
        "id": "harmukh-ganga",
        "title": "The ice-tears of Harmukh",
        "contributor": "The Gangabal pilgrimage families of Kangan",
        "snippet":
            "At the foot of Harmukh, the mountain whose peak no shadow dares cross, two high lakes "
            "lie like a gaze held open: Gangabal and Nundkol. Families who once walked there took "
            "back a fistful of cold dark water for every name they were remembering, and the "
            "mountain - they said - never once let a pilgrim fall. Melting snow feeds these lakes "
            "year-round, as though the Sacred itself agreed to keep the vow first.",
        "region": "Ganderbal",
        "tags": ["myth"],
        "read_time": 6,
    },
    {
        "id": "panzathang-fish",
        "title": "The fish that would not be caught",
        "contributor": "The shared village legend of Panzathang, Pampore",
        "snippet":
            "A cold spring near Panzathang runs so clear you can count a thousand fish from the "
            "bank, and - families of both faiths in the saffron belt agree - not one of them has "
            "ever been pulled up by a hook or a net. The fish are not afraid; they simply will not "
            "be taken, as though the spring made its own rule. Generations of children have dangled "
            "lines anyway, come home empty, and been glad of it.",
        "region": "Pampore",
        "tags": ["myth"],
        "read_time": 6,
    },
    {
        "id": "nunda-rishi-dastan",
        "title": "Nunda Rishi: the dastan of the silent saint",
        "contributor": "The dastan recitation tradition carried at Charar-e-Sharief",
        "snippet":
            "There is a dastan Kashmiri tellers kept whole across centuries of turmoil, about a "
            "shepherd's son who found speech a heavy thing and silence a tool. Sheikh Noor-ud-din "
            "- Nunda Rishi - herded goats, was laughed at, meditated inside a hollow tree, and "
            "became the saint whose prayers both Pandit and Muslim households still quote. The "
            "dastan is less about what he did than about what he refused: wealth, hunger, applause, "
            "and finally the silence he kept on a mountain the valley still looks to first.",
        "region": "Budgam",
        "tags": ["dastan", "mystic"],
        "read_time": 9,
    },
    {
        "id": "habba-khatoon",
        "title": "Habba Khatoon, the poet-queen of Sopore",
        "contributor": "The Chandhara oral tradition of the saffron belt, carried across generations of Kashmiri grandmothers",
        "snippet":
            "A girl from the saffron country of Pampore wrote love lyrics in Kashmiri so plain they "
            "felt like gossip, and became queen of the valley beside them. When Yusuf Shah "
            "Chak was called to Delhi and never allowed to return, Zainab - Habba Khatoon - is said "
            "to have wandered the banks of the Vitasta in a madness of singing, and the songs "
            "outlived the kingdom. Kashmir does not remember her as an empress; the name it "
            "keeps for her is Zoon - the moon - and her lyrics are still sung in the saffron "
            "fields she came from.",
        "region": "Pampore",
        "tags": ["dastan"],
        "read_time": 8,
    },
    {
        "id": "kangri-winters",
        "title": "Grandmother's kangri and the arithmetic of snow",
        "contributor": "A family memory from the Wazir Bagh households, Srinagar",
        "snippet":
            "The first snow taught Kashmiri children numbers before schoolbooks could: how many "
            "kangris under one pheran at a table for four, how long one willow-basket of embers "
            "should last, and how far a grandmother's wrist will carry her to feed it. A daat "
            "passed from hand to hand was not just warmth, it was a held place - three elbows "
            "leaning toward a stone of fire in a house that had no other clock. Snow fell, the "
            "kangri was topped, and the household kept its hours.",
        "region": "Srinagar",
        "tags": ["family"],
        "read_time": 6,
    },
    {
        "id": "harissa-samovar",
        "title": "Harissa before dawn: a kitchen of winter watches",
        "contributor": "A family memory of the Habba Kadal lanes, Srinagar",
        "snippet":
            "Harissa takes all night - pounded meat, cinnamon, fennel, patience, and then stone-"
            "grinding - and in the households that made it, someone was always awake to mind it. "
            "The samovar was stacked with charcoal while the lanes still rang silent and the "
            "outside windows were white, because the woman tending the degh had learned to read "
            "the colour of steam long before anyone trusted a clock with the hour. What is "
            "remembered is not the dish alone but the woken kitchen: one lamp, one pair of hands "
            "stirring, and the whole household's sleep bent around that one pot until first light.",
        "region": "Srinagar",
        "tags": ["family"],
        "read_time": 7,
    },
    {
        "id": "coppersmith-zaina-kadal",
        "title": "The coppersmith of Zaina Kadal",
        "contributor": "A Krala-khud (coppersmith-lane) family memory of Srinagar's old city",
        "snippet":
            "There was a lane in Zaina Kadal where every hammerstroke came back off seven thresholds "
            "at once, and a boy who grew up in it thought all Kashmir sounded like brass explaining "
            "something. His grandfather beat water-pots (jajeer) and samovars until the grain of the "
            "metal went glassy, and would not solder a seam until he had walked around the piece "
            "twice. Even now a good Kashmiri samovar passed between families is checked - not for "
            "the water it holds, but for the sound it makes when empty.",
        "region": "Srinagar",
        "tags": ["family", "craft"],
        "read_time": 7,
    },
    {
        "id": "dum-aloo-wedding",
        "title": "Aunt Gori's dum aloo and the taste of a wedding",
        "contributor": "A family memory carried out of a Tral kitchen",
        "snippet":
            "At a Tral wedding a wazwan has a fixed architecture, and every aunt has a fixed opinion "
            "about who built it right. Aunt Gori insisted dum aloo begins the night before - the "
            "potatoes pricked, fried in mustard oil till they brown like winter chillam, then "
            "drowned in a yoghurt-fennel lawasa that must never, under any argument, be hurried. "
            "Guests remember the bride and the band; the household remembers whose hands held the "
            "degh, and for how long.",
        "region": "Pulwama",
        "tags": ["family"],
        "read_time": 5,
    },
    {
        "id": "amarnath-secret",
        "title": "Amarnath: the secret in the cave",
        "contributor": "The yatra legend as recorded in the PIB account of the Amarnath Yatra",
        "snippet":
            "Shiva chose a cave for a secret so heavy that not even the mountainside should overhear "
            "it - and still, it is said, a pair of doves heard, and are born in that cave every "
            "season still. The ice Shiva-lingam inside swells with the summer melt as though the "
            "secret were being reformed in public every year and taken back by September. Pilgrims "
            "walk a trail the valley has known for centuries, and the secret remains what it was: "
            "a silence kept at altitude.",
        "region": "Anantnag",
        "tags": ["myth", "dastan"],
        "read_time": 7,
    },
]

# ============================================================================
# Pillar II - Sacred Geography (15 entries)
# Category: 'Shrine' | 'Spring' | 'Ruin'. Coordinates are approximate
# decimal-degree strings in the format the Sacred Geography filter grid uses.
# ============================================================================

satisar_places = [
    {
        "id": "hari-parbat",
        "name": "Hari Parbat · Sharika Devi",
        "kashmiri_name": "Har Parbat · Koh-e-Maran",
        "category": "Shrine",
        "description":
            "The hill at the breast of Srinagar carries three faiths in one stone. Its lower wall is "
            "a Mughal fort begun for Akbar in the 1590s, left unfinished for two centuries, then "
            "completed in 1808 for the Afghan governor Ata Mohammad Khan; up its flank stands the "
            "shrine of Sharika Bhagavati, the valley's own form of the Devi, whose rock the "
            "Sharika legend remembers. At the western foot, beside the Kathi Darwaza, the small "
            "mosque of Mulla Shah was raised in 1650 for Dara Shikoh's teacher. Few hills anywhere "
            "hold so compact a record of the valley's layered memory.",
        "coordinates": "34.099 N · 74.793 E",
    },
    {
        "id": "kheer-bhawani",
        "name": "Kheer Bhawani Spring",
        "kashmiri_name": "Kshir Bhawani",
        "category": "Spring",
        "description":
            "At Tulmulla the Devi's spring sits in a marble-ringed pool whose water is said to turn "
            "from crystal blue toward black with the fortunes of the land - a reading the old "
            "families made long before 1947 and 1990 gave the omen its weight. "
            "The present marble temple was rebuilt in 1912 by Maharaja Pratap Singh above a shrine "
            "kept far earlier in the Nilamata tradition. Every Jyeshtha Ashtami a great mela draws "
            "the community from across the valley and beyond, each household carrying kheer in "
            "brass and a face turned toward the water.",
        "coordinates": "34.087 N · 74.765 E",
    },
    {
        "id": "martand",
        "name": "Martand Sun Temple",
        "kashmiri_name": "Mandan · Surya Kshetra",
        "category": "Ruin",
        "description":
            "King Lalitaditya Muktapida of the Karkota dynasty raised this vast sun temple in the "
            "eighth century on a karewa plateau above Anantnag - one of the largest sun-temple "
            "complexes ever built in the subcontinent, a colonnaded courtyard that Kalhana's "
            "Rajatarangini already treats as wonder. Its grey limestone columns still stand "
            "shoulder to shoulder against the valley wind, framing a sanctuary once held in "
            "living water. The complex was badly damaged in the fifteenth century under Sikandar "
            "Butshikan and left roofless for centuries; what stands now is largely the "
            "Archaeological Survey's careful consolidation, set in a plateau light that makes the "
            "fragments read as architecture rather than wreckage.",
        "coordinates": "33.736 N · 75.221 E",
    },
    {
        "id": "sharda-peeth",
        "name": "Sharda Peeth",
        "kashmiri_name": "Sharada Pith",
        "category": "Shrine",
        "description":
            "In the Neelum (Kishanganga) valley, across the Line of Control from Kupwara, "
            "stands one of the great lost seats of "
            "Kashmiri learning. Sharada Peeth housed an ancient temple and university whose "
            "manuscript traditions drifted across the Himalayas for a thousand years - the "
            "Sharada alphabet, used for inscriptions across the north, takes its name from the "
            "goddess and the hillside here. Kashmiri Pandit families still name Sharada in "
            "marriage vows and mourning, calling a daughter's birth to the place the script "
            "came from. The shrine remains on the far side of a border the site predates by at "
            "least a thousand years.",
        "coordinates": "34.747 N · 74.233 E · Neelum Valley",
    },
    {
        "id": "avantiswamin",
        "name": "Avantipora Ruins",
        "kashmiri_name": "Avantipur",
        "category": "Ruin",
        "description":
            "King Avantivarman, founder of Kashmir's Utpala dynasty (855-883 CE), raised twin "
            "temples here by the Vitasta - Avantiswamin for Vishnu and Avantisvara for Shiva - "
            "with fluted columns, carved plinths and a scale that announces ambition even in "
            "fragment. Earthquake and wood-roofs reduced both, but the Archaeological Survey's "
            "standing reconstructions still read kin to the great Martand courtyard upriver. The "
            "site sits a short drive from Srinagar on the old Jammu road, announcing itself at a "
            "bend of the Jhelum long before the town reaches you.",
        "coordinates": "33.917 N · 75.017 E",
    },
    {
        "id": "verinag",
        "name": "Verinag Spring",
        "kashmiri_name": "Vyeth Votur",
        "category": "Spring",
        "description":
            "The Vitasta - the Jhelum, Maa Veth - is born here as a deep, still, fish-crowded "
            "spring at the foot of forested Pir Panjal slopes. Sultan Zain-ul-Abidin enclosed "
            "the spring itself in an octagonal stone pavilion of the fifteenth century, and the "
            "Mughals, Jahangir and Shah Jahan, laid a formal garden down its fall. Kashmiri "
            "families begin journeys at the water because the river begins here, and the "
            "pavilion reflections have been copied by painters since before photography existed.",
        "coordinates": "33.548 N · 75.181 E",
    },
    {
        "id": "shankaracharya",
        "name": "Shankaracharya Temple",
        "kashmiri_name": "Jyesteshwar",
        "category": "Shrine",
        "description":
            "Srinagar's oldest standing temple crowns the Takht-i-Sulaiman hill above Dal Lake, "
            "its sanctum a heavy octagonal cell of early sikhara masonry, attributed by tradition "
            "to King Gopaditya and carrying the sage Shankara's name from a later visit. Persian "
            "inscriptions on the walls record repair under Shah Jahan's governor, and the "
            "restorations of the 1920s gave the hill its present steps. The ascent keeps its "
            "character regardless: stone risers, wind, and a seated view of Dal, the old city and "
            "the Zabarwan crest in a single exhalation.",
        "coordinates": "34.084 N · 74.871 E",
    },
    {
        "id": "amarnath-cave",
        "name": "Amarnath Cave",
        "kashmiri_name": "Amernath",
        "category": "Shrine",
        "description":
            "At roughly 3,900 metres in the Lidder Valley's high Himalaya a cave holds - for a few "
            "summer weeks each year - an ice form worshipped as Shiva, formed drop by drop from "
            "melting snow through the roof. The yatra draws lakhs of pilgrims annually across "
            "century-old trail logic; the cave's shape, the two side forms of Parvati and Ganesha, "
            "and the legend of the doves who overheard Shiva's secret are all older records than "
            "any permit system. The site belongs in any sacred geography of Kashmir not only for "
            "faith but for architecture: the mountain builds a lingam every year and takes it back.",
        "coordinates": "34.216 N · 75.500 E · Lidder Valley",
    },
    {
        "id": "ganpatyar",
        "name": "Ganpatyar Temple",
        "kashmiri_name": "Ganaptyar",
        "category": "Shrine",
        "description":
            "By the Vitasta at Habba Kadal stands one of Srinagar's oldest Ganesha shrines - "
            "Ganpatyar, the house of Ganapati - where households traditionally make the first bow "
            "of any journey before setting out on the road. The temple's red-flagged gateway opens "
            "almost directly onto the water line, and on Ganesh Chaturthi the old-city lanes "
            "around it still fill with processions that end, as they long have, at the river. "
            "It is a small shrine of exact local importance: the threshold-blessing temple of "
            "an entire community's journeys.",
        "coordinates": "34.079 N · 74.796 E",
    },
    {
        "id": "zeashta-devi",
        "name": "Zeashta Devi Shrine",
        "kashmiri_name": "Zeasht Devi",
        "category": "Shrine",
        "description":
            "Below the Nishat slopes, near the Zaethyar ghat, the shrine of Zeashta Devi - the "
            "eldest-born goddess of the Zaethyar waters - sits a few minutes above the shoreline "
            "of the Dal basin. For generations of Kashmiri Pandit households she is an "
            "ancestral-clan deity, consulted at births, marriages and departures, and reached "
            "many an evening as conveniently by shikara as by path. The shrine's courtyard looks "
            "straight down the lake to Char Chinari, so that a visit is framed, almost always, "
            "by water on three sides.",
        "coordinates": "34.116 N · 74.879 E",
    },
    {
        "id": "vuchchar-bhawani",
        "name": "Vuchchar Bhawani Spring",
        "kashmiri_name": "Vuchhar Bhawani",
        "category": "Spring",
        "description":
            "In the saffron town of Bijbehara, under giant chinars on the banks of the Vitasta, "
            "a walled spring is kept for the goddess families call Vuchhar Bhawani - the "
            "'grandmother-mother', the one who watches over whatever is oldest in a household. "
            "The water runs cold and still and the walls of stone keep a low, chapel-"
            "quiet acoustics under the trees. Families arriving for Navreh, or before a marriage, "
            "have long come to this spring first, as though the town's tea, saffron and willow "
            "all flow somehow through her one basin.",
        "coordinates": "33.807 N · 75.113 E",
    },
    {
        "id": "pandrethan",
        "name": "Pandrethan Temple",
        "kashmiri_name": "Puranadhisthana",
        "category": "Ruin",
        "description":
            "Four kilometres below Srinagar on the Jhelum's eastern bank, among the trees of the "
            "old cantonment, stands a single small stone temple of the tenth century - Meru, "
            "minister to King Partha, raised it as Meruvarahsvamin, and it is one of the rare "
            "Kashmiri temples to keep its curved stone roof still standing. The sanctum is a "
            "small dark cell with the carved frame of its doorway intact, and the Archaeological "
            "Survey keeps the site almost too quietly. It rewards anyone looking for the valley's "
            "older masonry at a whisper rather than a shout.",
        "coordinates": "34.057 N · 74.860 E",
    },
    {
        "id": "gangabal",
        "name": "Gangabal Lakes",
        "kashmiri_name": "Gangbal",
        "category": "Spring",
        "description":
            "Beneath the seat-shaped summit of Harmukh lie two high lakes, Gangabal and Nundkol, "
            "whose outfall feeds the Sindhu river. For generations Gangabal was a destination of "
            "Kashmiri Pandit pilgrimage - the 'Harmukh Ganga', reached on foot after a hard "
            "mountain approach, where families historically performed rites for their departed "
            "and carried water down in copper pots. The water is dark, gravel-bottomed and "
            "extraordinarily cold, and the pilgrimage remains among the most physically "
            "demanding the community kept.",
        "coordinates": "34.448 N · 74.982 E · Harmukh massif",
    },
    {
        "id": "jwala-mukhi",
        "name": "Jwala Mukhi Shrine",
        "kashmiri_name": "Jwala Mukhi",
        "category": "Shrine",
        "description":
            "On the ridge above the town of Khrew, south-east of the valley basin, stands the "
            "shrine of the flame-goddess Jwala Mukhi - one of the Kashmiri Pandit community's "
            "most storied hill shrines, reached historically by a climb through forest and "
            "terraced slope. Her spring at Khrew, like the flame the temple remembers, is a "
            "natural phenomenon folded into devotion; local records tie the site to the wider "
            "Shakti-peetha geography of the region. The Ashtami mela at the shrine was long a "
            "fixed point of the community's summer.",
        "coordinates": "33.983 N · 74.967 E",
    },
    {
        "id": "shadipora-sangam",
        "name": "Shadipora Sangam · Vitasta-Sindhu",
        "kashmiri_name": "Vith-Sindhu Sangam",
        "category": "Spring",
        "description":
            "Shadipora is the quiet ghat at the confluence of the Vitasta and the Sindhu, where "
            "for centuries Kashmiri Pandit families brought the ashes of their dead to meet the "
            "two rivers together. It is not a temple or a ruin but a stretch of river kept for "
            "grief - willows, calm brown-green water, and a "
            "small stone platform that belongs to no one and everyone. In a community's sacred "
            "geography, this is the site where the valley accepted what was given up to it.",
        "coordinates": "34.247 N · 74.806 E",
    },
]

# ============================================================================
# Pillar III - Ritual Calendar (20 entries, 2026-2027)
# 2026 dates are exact, read from data/calendar2026.json. The two 2027
# entries are projected from the 2026 anchor and say so in their significance
# text. gregorian_date uses the human format: "Feb 15, 2026".
# ============================================================================

satisar_calendar = [
    {
        "id": "khetsimavas-2026",
        "festival_name": "Khetsimavas (Khichdi Amavasya)",
        "gregorian_date": "Jan 18, 2026",
        "lunar_tithi": "Magha Krishna Amavasya",
        "significance":
            "The dark-moon night that opens the ritual year's coldest stretch is kept with a single "
            "specific dish: khichdi, rice and moong beaten until soft, offered first to the "
            "household's vulnerable - elders, the ill, small children - before anyone else has a "
            "bowl. The rite names food as the first obligation of winter.",
        "ritual_items": [
            "Rice and moong dal for khichdi",
            "Ghee",
            "Salt and turmeric",
            "A clean swept hearth",
        ],
    },
    {
        "id": "gauri-tsoram-2026",
        "festival_name": "Gauri Tsoram · Goratrai",
        "gregorian_date": "Jan 21, 2026",
        "lunar_tithi": "Magha Shukla Tritiya",
        "significance":
            "A day kept for Parvati, the mountain-bride, by the girls and young women of the "
            "household - turmeric, rice, flowers and small household adornments are placed at the "
            "home shrine. It is one of the calendar's oldest continuous girls' rites in Kashmiri "
            "domestic life.",
        "ritual_items": [
            "Flowers",
            "Turmeric and rice",
            "Vermilion",
            "A small lamp",
        ],
    },
    {
        "id": "tiky-tsoram-2026",
        "festival_name": "Tiky Tsoram · Tripura Sundari",
        "gregorian_date": "Jan 22, 2026",
        "lunar_tithi": "Magha Shukla Chaturthi",
        "significance":
            "The fourth bright day of Magha is kept for Tripura Sundari, the goddess of the three "
            "cities, and falls the day before Basant Panchami - so the household's saffron turn "
            "begins here rather than at the panchami itself. Small rice-flour lamps and a "
            "turmeric plate are set before her, and the valley's first spring flowers come indoors.",
        "ritual_items": [
            "Rice flour for lamps",
            "Turmeric and vermilion",
            "The season's first flowers",
            "A small lamp for the home shrine",
        ],
    },
    {
        "id": "hur-ashtami-2026",
        "festival_name": "Hur Ashtami · Hur Aetham",
        "gregorian_date": "Feb 9, 2026",
        "lunar_tithi": "Phalguna Krishna Ashtami",
        "significance":
            "Hur Ashtami - the ashtami of Phalguna's dark fortnight - is the day that opens the "
            "whole Herath fortnight: the house is cleaned, mats beaten, quilts aired and old "
            "grudges set aside, so that Shiva's night finds nothing in the home to be ashamed of. "
            "Children shout the word 'Hur!' from lane to lane as the sweeping begins.",
        "ritual_items": [
            "House-cleaning (whole household)",
            "Brooms, wash-water, fresh grass mats",
            "Soda and salt for scouring",
        ],
    },
    {
        "id": "herath-2026",
        "festival_name": "Herath (Maha Shivratri · Walakh Tsoram)",
        "gregorian_date": "Feb 15, 2026",
        "lunar_tithi": "Phalguna Krishna Trayodashi",
        "significance":
            "Herath is Kashmir's deepest night - kept not in temples, whose doors shut for the "
            "day, but at home as a three-day family vigil around the Thal, the brass plate of "
            "walnuts set in water for Shiva and Parvati to tour the house. Every Kashmiri Pandit "
            "household's Herath carries its own fragments of story, and the walnuts put to soak "
            "tonight are heard opening through the fortnight to come.",
        "ritual_items": [
            "Walnuts (doon) in a plate of water",
            "Lotus stems (nadur)",
            "Collard greens (hak)",
            "Radish (muj)",
            "Rice and salt",
            "Vermilion and rice grains for the puja",
        ],
    },
    {
        "id": "salam-chaturdashi-2026",
        "festival_name": "Salam · Shiva Chaturdashi",
        "gregorian_date": "Feb 16, 2026",
        "lunar_tithi": "Phalguna Krishna Chaturdashi",
        "significance":
            "The day after Herath's peak is called Salam - the greeting, the peace-offering - when "
            "families rest from vigil and visit neighbours with sweets and rice-and-salt plates. "
            "The thirteenth night's intensity is let down with a household-wide kindness.",
        "ritual_items": [
            "Rice and salt on a plate",
            "Sweets for visiting",
            "A single lit lamp",
        ],
    },
    {
        "id": "doon-mavas-2026",
        "festival_name": "Doon Mavas",
        "gregorian_date": "Feb 17, 2026",
        "lunar_tithi": "Phalguna Krishna Amavasya",
        "significance":
            "On this amavasya the walnuts that have lain soaking in the Herath water since "
            "Trayodashi are finally taken out, cracked open, and read - family tradition holds "
            "that a fat kernel, a thin one, and the shape of the shell between them says something "
            "different each time. The water is not waste: it is poured on the tulsi and the seeds "
            "on the household threshold.",
        "ritual_items": [
            "The Herath walnuts (doon)",
            "A brass vessel (kosh) of soak-water",
            "A stone for cracking",
        ],
    },
    {
        "id": "teel-aetham-2026",
        "festival_name": "Teel Aetham",
        "gregorian_date": "Feb 24, 2026",
        "lunar_tithi": "Phalguna Shukla Saptami",
        "significance":
            "The 'eighth of sesame' closes the Herath month with a quiet domestic rite: sesame "
            "(teel) is roasted, offered, and mixed into small gifts for children and for birds, "
            "so that the season's last sweetness leaves nothing unremembered. Older households "
            "swear by teel-and-jaggery in the last cold weeks as the body's own climate verdict.",
        "ritual_items": [
            "Sesame (teel) and jaggery",
            "Small oil lamps",
            "Food for the birds",
        ],
    },
    {
        "id": "thaal-barun-2026",
        "festival_name": "Thaal Barun",
        "gregorian_date": "Mar 18, 2026",
        "lunar_tithi": "Chaitra Krishna Amavasya",
        "significance":
            "On the eve of Navreh the household head fills a brass thaal with rice, milk, salt, "
            "sugar, a mirror, a pen and inkpot, saffron, a silver coin and the new panchang, and "
            "covers it with a white cloth. Nothing of the year is read yet - the thaal is not "
            "looked at again until the reader opens their eyes on the morning of the new year.",
        "ritual_items": [
            "Brass thaal (plate)",
            "Barley and rice",
            "Milk, salt, sugar",
            "Saffron",
            "A mirror, pen and inkpot",
            "A silver coin",
            "The new panchang (calendar)",
        ],
    },
    {
        "id": "navreh-2026",
        "festival_name": "Navreh (Kashmiri New Year)",
        "gregorian_date": "Mar 19, 2026",
        "lunar_tithi": "Chaitra Shukla Pratipada",
        "significance":
            "Navreh, the Kashmiri new year, begins not with a bang but with an opening of eyes: "
            "the risen family member uncovers the prepared thaal and looks at it before anything "
            "else, reading the year in rice grains, coin edges and the mirror's seat. The day is "
            "spent on visits - the elders seen first, the young children fed first.",
        "ritual_items": [
            "The Navreh thaal, uncovered on waking",
            "Sweet rice and milk dishes",
            "New clothes",
            "Visits to elders",
        ],
    },
    {
        "id": "zang-trai-2026",
        "festival_name": "Zang Trai",
        "gregorian_date": "Mar 21, 2026",
        "lunar_tithi": "Chaitra Shukla Tritiya",
        "significance":
            "Two days after the new year, the married daughters of the household return to their "
            "parents' homes carrying rice, salt, jaggery and new cloth - Zang Trai, the festival "
            "of visits kept across generations as a woman's day of re-routing. It is also the day "
            "the year's wedding season traditionally opens.",
        "ritual_items": [
            "Rice and sugar",
            "Walnuts",
            "Salt",
            "New clothes for the visit",
        ],
    },
    {
        "id": "kheer-bhawani-mela-2026",
        "festival_name": "Kheer Bhawani Mela (Jyeshtha Ashtami)",
        "gregorian_date": "Jun 23, 2026",
        "lunar_tithi": "Jyeshtha Shukla Ashtami",
        "significance":
            "The largest single gathering of Kashmiri Pandit families in the calendar year: "
            "Jyeshtha Ashtami at the Devi's spring in Tulmulla, each household walking or "
            "travelling in with kheer in brass and a day spent among acquaintances renewed. "
            "The spring's colour is read by everyone present before a spoonful of offering goes "
            "in.",
        "ritual_items": [
            "Kheer (milk-and-rice offering) in a brass vessel",
            "Flowers for the pool",
            "A wick lamp for the spring",
            "Sleep kit for the overnight stay",
        ],
    },
    {
        "id": "kameshwar-puja-2026",
        "festival_name": "Kameshwar Puja (Kamadeva Pooja)",
        "gregorian_date": "Aug 12, 2026",
        "lunar_tithi": "Bhadrapada Krishna Chaturdashi",
        "significance":
            "One of Kashmiri Pandit households' largest home pujas, tied in local tradition to "
            "the story of Kamadeva, the god of desire, whose burning reduces desire itself to an "
            "ash that a worshipper can be trusted with. Households gather in one chosen house for "
            "the night and share the four-wick lamp, the rice-and-turmeric plate and the "
            "silver-in-the-plate, keeping the vigil collectively rather than alone.",
        "ritual_items": [
            "A plate of rice and turmeric",
            "A four-wick clay lamp",
            "Sugar-candy (mishri)",
            "Walnuts",
            "One silver coin",
        ],
    },
    {
        "id": "zarmae-satam-2026",
        "festival_name": "Zarmae-Satam (Sri Krishna Janmashtami)",
        "gregorian_date": "Sep 4, 2026",
        "lunar_tithi": "Ashwin Krishna Saptami",
        "significance":
            "Krishna's birthday, in the Kashmiri count on the seventh (Satam), is kept with a "
            "fast and a small cradle of Krishna rocked to song, the family's own version of "
            "Janmashtami with wazwan entirely absent and the food, by tradition, extremely plain. "
            "By midnight the fast is broken with a single bowl of milk and fruit.",
        "ritual_items": [
            "A small cradle and an image of infant Krishna",
            "Milk, butter and fruit",
            "A nightlamp kept till midnight",
            "Devotional songs",
        ],
    },
    {
        "id": "pann-roth-pooja-2026",
        "festival_name": "Pann Pooja (Roth Pooja · Vinayaka Tsoram)",
        "gregorian_date": "Sep 14, 2026",
        "lunar_tithi": "Ashwin Shukla Tritiya",
        "significance":
            "Roths - sweet flatbreads filled with poppy seed, sesame, cardamom and jaggery - are "
            "made in a firm evening of patterned dough and offered to Ganesha, the remover-of-"
            "obstacles, upon households' asks for the year's remaining season. The roth is shared "
            "with neighbours, the rite having been altogether a neighbourhood festival in the "
            "valley's lanes.",
        "ritual_items": [
            "Roths (sweet flatbread with poppy seed, sesame and jaggery)",
            "Wheat flour and ghee",
            "Cardamom",
            "Vermilion",
        ],
    },
    {
        "id": "diwali-prakash-diwas-2026",
        "festival_name": "Diwali · Prakash Diwas",
        "gregorian_date": "Nov 8, 2026",
        "lunar_tithi": "Margashirsha Krishna Trayodashi",
        "significance":
            "The Kashmiri Diwali is kept as Prakash Diwas, a day of lamps and light for the "
            "household and its roots - tochi and brass lamps stacked along the thresholds, the "
            "worst corner of the house swept first, and sweets sent first to the neighbour's "
            "plate rather than one's own. It is one of Kashmir's most quietly domestic festivals.",
        "ritual_items": [
            "Oil lamps (tochi)",
            "Sweets",
            "Rangoli (kol-kambri) at the threshold",
            "A clean swept courtyard",
        ],
    },
    {
        "id": "gaad-batt-2026",
        "festival_name": "Gaad Batt",
        "gregorian_date": "Dec 8, 2026",
        "lunar_tithi": "Pausha Krishna Chaturdashi",
        "significance":
            "Fish-and-rice is cooked and placed first for the Ghar Devata, the house's guardian, "
            "in a winter rite of settling old accounts and feeding the unseen residents of the "
            "structure. Traditionally the household head eats last, after the threshold.",
        "ritual_items": [
            "Freshwater fish (gaad)",
            "Rice",
            "Mustard oil",
            "Radish (muj) and salt",
        ],
    },
    {
        "id": "tiky-mavas-2026",
        "festival_name": "Tiky Mavas",
        "gregorian_date": "Dec 9, 2026",
        "lunar_tithi": "Pausha Krishna Amavasya",
        "significance":
            "The sesame amavasya of deep winter: teegol - little sweet tikkis of rice flour and "
            "sesame - are made by mothers for children and laid on the sill and the ledges for "
            "the crow, the dog, the squirrel and the small god of each. A night-vigil lamp is "
            "kept for the young and the old.",
        "ritual_items": [
            "Sesame (teel)",
            "Rice flour",
            "Jaggery",
            "Oil lamps",
            "Teegol designs for children",
        ],
    },
    {
        "id": "herath-2027",
        "festival_name": "Herath (Maha Shivratri · Walakh Tsoram) · 2027",
        "gregorian_date": "Mar 5, 2027",
        "lunar_tithi": "Phalguna Krishna Trayodashi (approx.)",
        "significance":
            "The same three-day home vigil around the Thal of walnuts, held one year on from the "
            "2026 Herath, at the projected Trayodashi of Phalguna Krishna paksha. The date is an "
            "approximation beyond the curated calendar and should be confirmed against a 2027 "
            "panchang before travel or invitation is planned.",
        "ritual_items": [
            "Walnuts (doon) in water",
            "Lotus stems (nadur)",
            "Collard greens (hak)",
            "Rice and salt",
            "Vermilion and rice grains",
        ],
    },
    {
        "id": "navreh-2027",
        "festival_name": "Navreh (Kashmiri New Year) · 2027",
        "gregorian_date": "Apr 7, 2027",
        "lunar_tithi": "Chaitra Shukla Pratipada (approx.)",
        "significance":
            "The Kashmiri new year in 2027, kept with the same opened-eyes thaal ritual of rice, "
            "mirror, coin and panchang described for 2026, at the projected Chaitra Shukla "
            "Pratipada. Projected beyond the curated calendar - confirm against a 2027 panchang.",
        "ritual_items": [
            "The Navreh thaal, uncovered on waking",
            "Rice, milk, salt and sugar",
            "A silver coin",
            "Mirror, pen and inkpot",
            "The new panchang",
        ],
    },
]


# ---------------------------------------------------------------------------
# Small self-check, safe to run:  python seed_data.py
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    assert len(satisar_stories) == 15, f"expected 15 stories, found {len(satisar_stories)}"
    assert len(satisar_places) == 15, f"expected 15 places, found {len(satisar_places)}"
    assert len(satisar_calendar) == 20, f"expected 20 calendar entries, found {len(satisar_calendar)}"

    _story_fields = {"id", "title", "contributor", "snippet", "region", "tags", "read_time"}
    _place_fields = {"id", "name", "kashmiri_name", "category", "description", "coordinates"}
    _cal_fields = {"id", "festival_name", "gregorian_date", "lunar_tithi", "significance", "ritual_items"}

    for entry in satisar_stories:
        assert set(entry) == _story_fields, f"story {entry['id']} has wrong fields: {sorted(entry)}"
        assert isinstance(entry["read_time"], int) and entry["read_time"] >= 3
        assert isinstance(entry["tags"], list) and all(isinstance(t, str) for t in entry["tags"])

    for entry in satisar_places:
        assert set(entry) == _place_fields, f"place {entry['id']} has wrong fields: {sorted(entry)}"
        assert entry["category"] in ("Shrine", "Spring", "Ruin"), f"bad category on {entry['id']}"

    for entry in satisar_calendar:
        assert set(entry) == _cal_fields, f"calendar {entry['id']} has wrong fields: {sorted(entry)}"
        assert isinstance(entry["ritual_items"], list) and all(isinstance(i, str) for i in entry["ritual_items"])

    ids = [e["id"] for e in satisar_stories] + [e["id"] for e in satisar_places] + [e["id"] for e in satisar_calendar]
    assert len(ids) == len(set(ids)), "duplicate ids across collections"

    print(f"seed_data.py OK: {len(satisar_stories)} stories · {len(satisar_places)} places · {len(satisar_calendar)} calendar entries")
