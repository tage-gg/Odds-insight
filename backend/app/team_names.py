"""Shared, deterministic football names. Unknown identities stay unmatched.

Normalise typography and known aliases, but retain team class (women/youth/
reserves). Never infer identity from fuzzy spelling, city names or kickoff alone.
"""
import re
import unicodedata


def spelling(name):
    text = unicodedata.normalize('NFKD', name.casefold()).translate(str.maketrans({'ø': 'o', 'æ': 'ae', 'ł': 'l'}))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = text.replace('&', ' and ')
    text = re.sub(r"[’'`]", '', text)
    return ' '.join(re.sub(r'[^\w]+', ' ', text).split())


# Canonical English country names and Norwegian/provider variants.
COUNTRIES = {
    'norway': 'Norge', 'denmark': 'Danmark', 'sweden': 'Sverige',
    'germany': 'Tyskland', 'france': 'Frankrike', 'spain': 'Spania',
    'italy': 'Italia', 'netherlands': 'Nederland|Holland', 'turkey': 'Tyrkia|Türkiye|Turkiye',
    'iceland': 'Island', 'finland': 'Finland', 'switzerland': 'Sveits',
    'austria': 'Østerrike', 'belgium': 'Belgia', 'poland': 'Polen',
    'czechia': 'Tsjekkia|Czech Republic', 'croatia': 'Kroatia',
    'serbia': 'Serbia', 'greece': 'Hellas', 'hungary': 'Ungarn',
    'ireland': 'Irland|Republic of Ireland', 'northern ireland': 'Nord-Irland',
    'scotland': 'Skottland', 'estonia': 'Estland', 'latvia': 'Latvia',
    'lithuania': 'Litauen', 'romania': 'Romania', 'ukraine': 'Ukraina',
    'belarus': 'Hviterussland', 'russia': 'Russland', 'cyprus': 'Kypros',
    'north macedonia': 'Nord-Makedonia', 'faroe islands': 'Færøyene',
    'bosnia and herzegovina': 'Bosnia-Hercegovina|Bosnia & Herzegovina',
    'kazakhstan': 'Kasakhstan', 'azerbaijan': 'Aserbajdsjan', 'georgia': 'Georgia',
    'brazil': 'Brasil', 'mexico': 'Mexico', 'united states': 'USA|United States of America',
    'south korea': 'Sør-Korea|Korea Republic|Korea Rep', 'north korea': 'Nord-Korea|Korea DPR',
    'china': 'Kina|China PR', 'japan': 'Japan', 'philippines': 'Filippinene',
    'saudi arabia': 'Saudi-Arabia', 'iraq': 'Irak', 'iran': 'Iran',
    'south africa': 'Sør-Afrika', 'south sudan': 'Sør-Sudan',
    'ivory coast': "Elfenbenskysten|Côte d’Ivoire", 'cameroon': 'Kamerun',
    'congo': 'Kongo|Republic of Congo', 'dr congo': 'DR Kongo|Congo DR|Democratic Republic of Congo',
    'morocco': 'Marokko', 'algeria': 'Algerie', 'tunisia': 'Tunisia',
    'mozambique': 'Mosambik', 'madagascar': 'Madagaskar', 'cape verde': 'Kapp Verde|Cabo Verde',
    'egypt': 'Egypt', 'ethiopia': 'Etiopia', 'equatorial guinea': 'Ekvatorial-Guinea',
    'central african republic': 'Den sentralafrikanske republikk',
    'new zealand': 'New Zealand',
    'armenia': 'Armenia', 'albania': 'Albania', 'moldova': 'Moldova',
    'luxembourg': 'Luxemburg', 'liechtenstein': 'Liechtenstein',
    'slovakia': 'Slovakia', 'slovenia': 'Slovenia', 'bulgaria': 'Bulgaria',
    'portugal': 'Portugal', 'england': 'England', 'wales': 'Wales',
    'montenegro': 'Montenegro', 'kosovo': 'Kosovo', 'malta': 'Malta',
    'australia': 'Australia', 'argentina': 'Argentina', 'chile': 'Chile',
    'colombia': 'Colombia', 'peru': 'Peru', 'uruguay': 'Uruguay',
    'ecuador': 'Ecuador', 'venezuela': 'Venezuela', 'bolivia': 'Bolivia',
    'paraguay': 'Paraguay', 'canada': 'Canada', 'costa rica': 'Costa Rica',
    'honduras': 'Honduras', 'jamaica': 'Jamaica', 'panama': 'Panama',
    'dominican republic': 'Den dominikanske republikk',
    'uzbekistan': 'Usbekistan', 'kyrgyzstan': 'Kirgisistan',
    'tajikistan': 'Tadsjikistan', 'lebanon': 'Libanon', 'syria': 'Syria',
    'jordan': 'Jordan', 'palestine': 'Palestina',
    'united arab emirates': 'De forente arabiske emirater|UAE',
    'indonesia': 'Indonesia', 'thailand': 'Thailand', 'vietnam': 'Vietnam',
    'nigeria': 'Nigeria', 'ghana': 'Ghana', 'senegal': 'Senegal',
    'zambia': 'Zambia', 'zimbabwe': 'Zimbabwe', 'kenya': 'Kenya',
    'tanzania': 'Tanzania', 'uganda': 'Uganda', 'mali': 'Mali',
    'guinea bissau': 'Guinea-Bissau', 'sao tome and principe': 'São Tomé og Príncipe',
}

# Explicit club identities; do not remove words like City/United or arbitrary
# initials globally. Keep translations and provider abbreviations explicit.
CLUBS = {
    'brann': 'SK Brann', 'viking': 'Viking FK', 'bodo glimt': 'FK Bodø/Glimt|Bodø/Glimt',
    'rosenborg': 'Rosenborg BK', 'molde': 'Molde FK', 'tromso': 'Tromsø IL',
    'fredrikstad': 'Fredrikstad FK', 'kristiansund': 'Kristiansund BK',
    'sandefjord': 'Sandefjord Fotball', 'haugesund': 'FK Haugesund',
    'stromsgodset': 'Strømsgodset IF', 'valerenga': 'Vålerenga IF',
    'kfum oslo': 'KFUM', 'hamkam': 'Ham-Kam', 'start': 'IK Start',
    'aalesund': 'Aalesunds FK|Aalesund FK', 'sarpsborg 08': 'Sarpsborg 08 FF|Sarpsborg',
    'stabæk': 'Stabæk Fotball|Stabæk IF', 'asane': 'Åsane Fotball',
    'moss': 'Moss FK', 'kongsvinger': 'Kongsvinger IL|Kongsvinger IL Toppfotball',
    'hodd': 'IL Hødd', 'odd': 'Odds BK|Odd BK', 'strommen': 'Strømmen IF',
    'ranheim': 'Ranheim IL', 'egersund': 'Egersund IK|Egersunds',
    'ehime': 'Ehime FC', 'gifu': 'FC Gifu', 'tochigi city': 'Tochigi City FC',
    'sanfrecce hiroshima': 'Hiroshima Sanfrecce FC',
    'consadole sapporo': 'Hokkaido Consadole Sapporo', 'fagiano okayama': 'Fagiano Okayama FC',
    'fujieda myfc': 'Fujieda', 'nagoya grampus': 'Nagoya Grampus Eight',
    'jef united chiba': 'JEF United|JEF United Ichihara Chiba',
    'matsumoto yamaga': 'Matsumoto Yamaga FC', 'fukushima united': 'Fukushima United FC',
    'tokyo verdy': 'Tokyo Verdy 1969', 'new york red bulls': 'NY Red Bulls',
    'st louis city': 'Saint Louis City SC|St. Louis CITY|St Louis City SC',
    'boreham wood': 'Boreham Wood FC', 'kidderminster harriers': 'Kidderminster Harriers FC|Kidderminster',
    'hartlepool united': 'Hartlepool United FC', 'harrogate town': 'Harrogate Town AFC|Harrogate',
    'hornchurch': 'Hornchurch FC|AFC Hornchurch', 'aldershot town': 'Aldershot Town FC|Aldershot',
    'wealdstone': 'Wealdstone FC', 'barrow': 'Barrow AFC', 'scunthorpe united': 'Scunthorpe United FC',
    'gateshead': 'Gateshead FC', 'altrincham': 'Altrincham FC', 'yeovil town': 'Yeovil',
    'worthing': 'Worthing FC', 'woking': 'Woking FC', 'solihull moors': 'Solihull Moors FC',
    'halifax town': 'FC Halifax Town|Halifax Town FC|Halifax', 'boston united': 'Boston United FC|Boston Utd',
    'fylde': 'AFC Fylde', 'brackley town': 'Brackley Town FC', 'ebbsfleet united': 'Ebbsfleet United FC',
    'chesterfield': 'Chesterfield FC', 'tranmere rovers': 'Tranmere Rovers FC|Tranmere',
    'accrington stanley': 'Accrington Stanley FC|Accrington', 'cheltenham town': 'Cheltenham',
    'gillingham': 'Gillingham FC', 'newport county': 'Newport', 'leyton orient': 'Leyton Orient FC',
    'plymouth argyle': 'Plymouth Argyle FC|Plymouth', 'crewe alexandra': 'Crewe',
    'bristol rovers': 'Bristol Rovers FC', 'exeter city': 'Exeter',
    'rotherham united': 'Rotherham United FC|Rotherham', 'shrewsbury town': 'Shrewsbury Town FC|Shrewsbury',
    'bradford city': 'Bradford City FC|Bradford', 'salford city': 'Salford City FC',
    'fleetwood town': 'Fleetwood', 'burton albion': 'Burton Albion FC|Burton',
    'huddersfield town': 'Huddersfield', 'rochdale': 'Rochdale AFC', 'swindon town': 'Swindon',
    'manchester united': 'Man Utd|Man United|Manchester Utd',
    'manchester city': 'Man City', 'newcastle united': 'Newcastle|Newcastle Utd',
    'west ham united': 'West Ham|West Ham Utd',
    'leeds united': 'Leeds|Leeds Utd', 'sheffield united': 'Sheffield Utd',
    'nottingham forest': 'Nottm Forest',
    'wolverhampton wanderers': 'Wolves|Wolverhampton',
    'tottenham hotspur': 'Tottenham|Spurs', 'brighton and hove albion': 'Brighton|Brighton & Hove Albion',
    'leicester city': 'Leicester', 'ipswich town': 'Ipswich',
    'bayern munich': 'Bayern München|Bayern Munchen|FC Bayern München|Bayern Munich',
    'borussia dortmund': 'Dortmund|BVB|BV Borussia Dortmund',
    'borussia monchengladbach': 'Borussia Mönchengladbach|Borussia M gladbach|Mönchengladbach',
    'fc cologne': '1. FC Köln|FC Köln|Köln|Cologne',
    'nuremberg': '1. FC Nürnberg|Nürnberg|FC Nurnberg',
    'mainz 05': '1. FSV Mainz 05|FSV Mainz 05|Mainz',
    'bayer leverkusen': 'Bayer 04 Leverkusen|Leverkusen',
    'inter milan': 'Inter|Internazionale|FC Internazionale Milano',
    'ac milan': 'Milan|AC Milano', 'as roma': 'Roma',
    'juventus': 'Juventus Turin', 'napoli': 'SSC Napoli',
    'paris saint germain': 'PSG|Paris SG|Paris Saint-Germain',
    'marseille': 'Olympique Marseille|Olympique de Marseille',
    'lyon': 'Olympique Lyon|Olympique Lyonnais',
    'atletico madrid': 'Atlético Madrid|Atletico de Madrid|Atlético de Madrid',
    'athletic bilbao': 'Athletic Club|Athletic Club Bilbao',
    'real sociedad': 'Real Sociedad San Sebastian', 'real betis': 'Real Betis Balompié',
    'sporting lisbon': 'Sporting CP|Sporting Clube de Portugal',
    'benfica': 'SL Benfica', 'porto': 'FC Porto',
    'psv eindhoven': 'PSV', 'ajax': 'Ajax Amsterdam|AFC Ajax',
    'fc copenhagen': 'FC København|København|FC Kobenhavn',
    'brondby': 'Brøndby IF', 'malmo': 'Malmö FF', 'ifk gothenburg': 'IFK Göteborg',
    'red star belgrade': 'Crvena Zvezda|FK Crvena Zvezda',
    'dynamo kyiv': 'Dynamo Kiev|Dinamo Kiev|Dinamo Kyiv',
    'shakhtar donetsk': 'Shakhtar Donetsk|Sjakhtar Donetsk',
    'olympiacos': 'Olympiakos|Olympiakos Piraeus|Olympiacos Piraeus',
    'arsenal': 'Arsenal FC', 'chelsea': 'Chelsea FC', 'liverpool': 'Liverpool FC',
    'barcelona': 'FC Barcelona', 'real madrid': 'Real Madrid CF',

}

ALIASES = {}
for canonical, variants in {**COUNTRIES, **CLUBS}.items():
    for variant in [canonical, *variants.split('|')]:
        key = spelling(variant)
        target = spelling(canonical)
        if key in ALIASES and ALIASES[key] != target:
            raise ValueError(f'Conflicting team alias: {variant}')
        ALIASES[key] = target


def team_key(name):
    key = spelling(name)
    # Class markers may precede the club name or follow it, in either order.
    # Preserve every marker; an unclassified team never equals a youth/women's team.
    qualifiers = set()
    marker = (r"(?:u[ ]?(\d{2})|under[ ]?(\d{2})|"
              r"(women|woman|womens|kvinner elite|kvinner|damer|ladies|w|k)|"
              r"(reserves|reserve|res)|(iii|ii|b|2|3)|([gj])[ ]?(\d{2}))")
    while True:
        match = re.search(r' ' + marker + r'$', key)
        prefix = False
        if not match:
            # Single letters at the start can be club initials, not team classes.
            match = re.match(r'(?:u[ ]?(\d{2})|under[ ]?(\d{2})|'
                             r'(women|womens|kvinner|damer|ladies)) ', key)
            prefix = True
        if not match:
            break
        values = match.groups() + (None,) * (7 - len(match.groups()))
        age1, age2, women, reserves, squad, gender, age = values
        if age1 or age2 or age:
            qualifiers.add('u' + (age1 or age2 or age))
            if gender == 'j':
                qualifiers.add('women')
        elif women:
            qualifiers.add('women')
        elif reserves:
            qualifiers.add('reserves')
        else:
            qualifiers.add({'ii': 'squad2', '2': 'squad2', 'iii': 'squad3', '3': 'squad3', 'b': 'squadb'}[squad])
        key = key[match.end():] if prefix else key[:match.start()]
    canonical = ALIASES.get(key)
    if canonical is None:
        # Resolve optional football-club affixes only against a known identity.
        # Do not strip arbitrary initials or collapse unknown club names.
        short = re.sub(r'^(?:fc|afc|f c|a f c) ', '', key)
        short = re.sub(r' (?:fc|afc|cf|f c|a f c|c f)$', '', short)
        canonical = ALIASES.get(short, key)
    return canonical + ''.join('|' + item for item in sorted(qualifiers))
