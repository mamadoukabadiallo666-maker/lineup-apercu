"""Détection du pays d’un utilisateur, pour le tableau de bord administrateur.

Trois sources, sans jamais bloquer une inscription :
1. l’en-tête Cloudflare country (si le site est derrière Cloudflare) ;
2. le fuseau horaire du téléphone, envoyé par le formulaire d’inscription ;
3. à défaut, une recherche sur l’adresse IP via ip-api.com (délai très court).
"""
import json
import urllib.request
from ipaddress import ip_address

# Fuseaux horaires courants -> (code ISO, nom français du pays)
TIMEZONE_COUNTRY = {
    "Africa/Abidjan": ("CI", "Côte d’Ivoire"),
    "Africa/Accra": ("GH", "Ghana"),
    "Africa/Addis_Ababa": ("ET", "Éthiopie"),
    "Africa/Algiers": ("DZ", "Algérie"),
    "Africa/Antananarivo": ("MG", "Madagascar"),
    "Africa/Asmara": ("ER", "Érythrée"),
    "Africa/Bamako": ("ML", "Mali"),
    "Africa/Bangui": ("CF", "République centrafricaine"),
    "Africa/Banjul": ("GM", "Gambie"),
    "Africa/Bissau": ("GW", "Guinée-Bissau"),
    "Africa/Blantyre": ("MW", "Malawi"),
    "Africa/Brazzaville": ("CG", "Congo"),
    "Africa/Bujumbura": ("BI", "Burundi"),
    "Africa/Cairo": ("EG", "Égypte"),
    "Africa/Cape_Verde": ("CV", "Cap-Vert"),
    "Africa/Casablanca": ("MA", "Maroc"),
    "Africa/Conakry": ("GN", "Guinée"),
    "Africa/Dakar": ("SN", "Sénégal"),
    "Africa/Dar_es_Salaam": ("TZ", "Tanzanie"),
    "Africa/Djibouti": ("DJ", "Djibouti"),
    "Africa/Douala": ("CM", "Cameroun"),
    "Africa/El_Aaiun": ("EH", "Sahara occidental"),
    "Africa/Freetown": ("SL", "Sierra Leone"),
    "Africa/Gaborone": ("BW", "Botswana"),
    "Africa/Harare": ("ZW", "Zimbabwe"),
    "Africa/Johannesburg": ("ZA", "Afrique du Sud"),
    "Africa/Juba": ("SS", "Soudan du Sud"),
    "Africa/Kampala": ("UG", "Ouganda"),
    "Africa/Khartoum": ("SD", "Soudan"),
    "Africa/Kigali": ("RW", "Rwanda"),
    "Africa/Kinshasa": ("CD", "République démocratique du Congo"),
    "Africa/Lagos": ("NG", "Nigeria"),
    "Africa/Libreville": ("GA", "Gabon"),
    "Africa/Lome": ("TG", "Togo"),
    "Africa/Luanda": ("AO", "Angola"),
    "Africa/Lusaka": ("ZM", "Zambie"),
    "Africa/Malabo": ("GQ", "Guinée équatoriale"),
    "Africa/Maputo": ("MZ", "Mozambique"),
    "Africa/Mogadishu": ("SO", "Somalie"),
    "Africa/Monrovia": ("LR", "Libéria"),
    "Africa/Nairobi": ("KE", "Kenya"),
    "Africa/Ndjamena": ("TD", "Tchad"),
    "Africa/Niamey": ("NE", "Niger"),
    "Africa/Nouakchott": ("MR", "Mauritanie"),
    "Africa/Ouagadougou": ("BF", "Burkina Faso"),
    "Africa/Porto-Novo": ("BJ", "Bénin"),
    "Africa/Sao_Tome": ("ST", "Sao Tomé-et-Principe"),
    "Africa/Tripoli": ("LY", "Libye"),
    "Africa/Tunis": ("TN", "Tunisie"),
    "Africa/Windhoek": ("NA", "Namibie"),
    "America/Anchorage": ("US", "États-Unis"),
    "America/Argentina/Buenos_Aires": ("AR", "Argentine"),
    "America/Asuncion": ("PY", "Paraguay"),
    "America/Barbados": ("BB", "Barbade"),
    "America/Belize": ("BZ", "Belize"),
    "America/Bogota": ("CO", "Colombie"),
    "America/Caracas": ("VE", "Venezuela"),
    "America/Cayenne": ("GF", "Guyane"),
    "America/Chicago": ("US", "États-Unis"),
    "America/Costa_Rica": ("CR", "Costa Rica"),
    "America/Denver": ("US", "États-Unis"),
    "America/Edmonton": ("CA", "Canada"),
    "America/El_Salvador": ("SV", "Salvador"),
    "America/Fortaleza": ("BR", "Brésil"),
    "America/Guatemala": ("GT", "Guatemala"),
    "America/Guayaquil": ("EC", "Équateur"),
    "America/Guyana": ("GY", "Guyana"),
    "America/Halifax": ("CA", "Canada"),
    "America/Havana": ("CU", "Cuba"),
    "America/Jamaica": ("JM", "Jamaïque"),
    "America/La_Paz": ("BO", "Bolivie"),
    "America/Lima": ("PE", "Pérou"),
    "America/Los_Angeles": ("US", "États-Unis"),
    "America/Managua": ("NI", "Nicaragua"),
    "America/Manaus": ("BR", "Brésil"),
    "America/Mexico_City": ("MX", "Mexique"),
    "America/Montevideo": ("UY", "Uruguay"),
    "America/Montreal": ("CA", "Canada"),
    "America/Nassau": ("BS", "Bahamas"),
    "America/New_York": ("US", "États-Unis"),
    "America/Panama": ("PA", "Panama"),
    "America/Paramaribo": ("SR", "Suriname"),
    "America/Phoenix": ("US", "États-Unis"),
    "America/Port-au-Prince": ("HT", "Haïti"),
    "America/Port_of_Spain": ("TT", "Trinité-et-Tobago"),
    "America/Puerto_Rico": ("PR", "Porto Rico"),
    "America/Recife": ("BR", "Brésil"),
    "America/Santiago": ("CL", "Chili"),
    "America/Santo_Domingo": ("DO", "République dominicaine"),
    "America/Sao_Paulo": ("BR", "Brésil"),
    "America/Tegucigalpa": ("HN", "Honduras"),
    "America/Tijuana": ("MX", "Mexique"),
    "America/Toronto": ("CA", "Canada"),
    "America/Vancouver": ("CA", "Canada"),
    "America/Winnipeg": ("CA", "Canada"),
    "Asia/Abu_Dhabi": ("AE", "Émirats arabes unis"),
    "Asia/Aden": ("YE", "Yémen"),
    "Asia/Almaty": ("KZ", "Kazakhstan"),
    "Asia/Amman": ("JO", "Jordanie"),
    "Asia/Ashgabat": ("TM", "Turkménistan"),
    "Asia/Baghdad": ("IQ", "Irak"),
    "Asia/Bahrain": ("BH", "Bahreïn"),
    "Asia/Baku": ("AZ", "Azerbaïdjan"),
    "Asia/Bangkok": ("TH", "Thaïlande"),
    "Asia/Beirut": ("LB", "Liban"),
    "Asia/Bishkek": ("KG", "Kirghizistan"),
    "Asia/Calcutta": ("IN", "Inde"),
    "Asia/Chongqing": ("CN", "Chine"),
    "Asia/Colombo": ("LK", "Sri Lanka"),
    "Asia/Damascus": ("SY", "Syrie"),
    "Asia/Dhaka": ("BD", "Bangladesh"),
    "Asia/Dubai": ("AE", "Émirats arabes unis"),
    "Asia/Dushanbe": ("TJ", "Tadjikistan"),
    "Asia/Ho_Chi_Minh": ("VN", "Viêt Nam"),
    "Asia/Hong_Kong": ("HK", "Hong Kong"),
    "Asia/Jakarta": ("ID", "Indonésie"),
    "Asia/Kabul": ("AF", "Afghanistan"),
    "Asia/Karachi": ("PK", "Pakistan"),
    "Asia/Kathmandu": ("NP", "Népal"),
    "Asia/Kolkata": ("IN", "Inde"),
    "Asia/Kuala_Lumpur": ("MY", "Malaisie"),
    "Asia/Kuwait": ("KW", "Koweït"),
    "Asia/Makassar": ("ID", "Indonésie"),
    "Asia/Manila": ("PH", "Philippines"),
    "Asia/Muscat": ("OM", "Oman"),
    "Asia/Nicosia": ("CY", "Chypre"),
    "Asia/Phnom_Penh": ("KH", "Cambodge"),
    "Asia/Pyongyang": ("KP", "Corée du Nord"),
    "Asia/Qatar": ("QA", "Qatar"),
    "Asia/Riyadh": ("SA", "Arabie saoudite"),
    "Asia/Saigon": ("VN", "Viêt Nam"),
    "Asia/Seoul": ("KR", "Corée du Sud"),
    "Asia/Shanghai": ("CN", "Chine"),
    "Asia/Singapore": ("SG", "Singapour"),
    "Asia/Taipei": ("TW", "Taïwan"),
    "Asia/Tashkent": ("UZ", "Ouzbékistan"),
    "Asia/Tbilisi": ("GE", "Géorgie"),
    "Asia/Tehran": ("IR", "Iran"),
    "Asia/Tokyo": ("JP", "Japon"),
    "Asia/Ulaanbaatar": ("MN", "Mongolie"),
    "Asia/Urumqi": ("CN", "Chine"),
    "Asia/Vientiane": ("LA", "Laos"),
    "Asia/Yangon": ("MM", "Birmanie"),
    "Asia/Yerevan": ("AM", "Arménie"),
    "Atlantic/Canary": ("ES", "Espagne"),
    "Atlantic/Reykjavik": ("IS", "Islande"),
    "Australia/Adelaide": ("AU", "Australie"),
    "Australia/Brisbane": ("AU", "Australie"),
    "Australia/Melbourne": ("AU", "Australie"),
    "Australia/Perth": ("AU", "Australie"),
    "Australia/Sydney": ("AU", "Australie"),
    "Europe/Amsterdam": ("NL", "Pays-Bas"),
    "Europe/Andorra": ("AD", "Andorre"),
    "Europe/Athens": ("GR", "Grèce"),
    "Europe/Belgrade": ("RS", "Serbie"),
    "Europe/Berlin": ("DE", "Allemagne"),
    "Europe/Bern": ("CH", "Suisse"),
    "Europe/Bratislava": ("SK", "Slovaquie"),
    "Europe/Brussels": ("BE", "Belgique"),
    "Europe/Bucharest": ("RO", "Roumanie"),
    "Europe/Budapest": ("HU", "Hongrie"),
    "Europe/Chisinau": ("MD", "Moldavie"),
    "Europe/Copenhagen": ("DK", "Danemark"),
    "Europe/Dublin": ("IE", "Irlande"),
    "Europe/Frankfurt": ("DE", "Allemagne"),
    "Europe/Geneva": ("CH", "Suisse"),
    "Europe/Helsinki": ("FI", "Finlande"),
    "Europe/Istanbul": ("TR", "Turquie"),
    "Europe/Kiev": ("UA", "Ukraine"),
    "Europe/Kyiv": ("UA", "Ukraine"),
    "Europe/Lisbon": ("PT", "Portugal"),
    "Europe/Ljubljana": ("SI", "Slovénie"),
    "Europe/London": ("GB", "Royaume-Uni"),
    "Europe/Luxembourg": ("LU", "Luxembourg"),
    "Europe/Madrid": ("ES", "Espagne"),
    "Europe/Malta": ("MT", "Malte"),
    "Europe/Milan": ("IT", "Italie"),
    "Europe/Minsk": ("BY", "Biélorussie"),
    "Europe/Monaco": ("MC", "Monaco"),
    "Europe/Moscow": ("RU", "Russie"),
    "Europe/Munich": ("DE", "Allemagne"),
    "Europe/Oslo": ("NO", "Norvège"),
    "Europe/Paris": ("FR", "France"),
    "Europe/Podgorica": ("ME", "Monténégro"),
    "Europe/Prague": ("CZ", "Tchéquie"),
    "Europe/Riga": ("LV", "Lettonie"),
    "Europe/Rome": ("IT", "Italie"),
    "Europe/Sarajevo": ("BA", "Bosnie-Herzégovine"),
    "Europe/Skopje": ("MK", "Macédoine du Nord"),
    "Europe/Sofia": ("BG", "Bulgarie"),
    "Europe/Stockholm": ("SE", "Suède"),
    "Europe/Tallinn": ("EE", "Estonie"),
    "Europe/Tirana": ("AL", "Albanie"),
    "Europe/Vienna": ("AT", "Autriche"),
    "Europe/Vilnius": ("LT", "Lituanie"),
    "Europe/Warsaw": ("PL", "Pologne"),
    "Europe/Zagreb": ("HR", "Croatie"),
    "Europe/Zurich": ("CH", "Suisse"),
    "Indian/Comoros": ("KM", "Comores"),
    "Indian/Mauritius": ("MU", "Maurice"),
    "Indian/Seychelles": ("SC", "Seychelles"),
    "Pacific/Auckland": ("NZ", "Nouvelle-Zélande"),
    "Pacific/Fiji": ("FJ", "Fidji"),
    "Pacific/Honolulu": ("US", "États-Unis"),
    "Pacific/Port_Moresby": ("PG", "Papouasie-Nouvelle-Guinée"),
}

COUNTRY_NAMES = {}
for _code, _name in TIMEZONE_COUNTRY.values():
    COUNTRY_NAMES.setdefault(_code, _name)
COUNTRY_NAMES.update({"FR": "France", "US": "États-Unis", "GB": "Royaume-Uni", "GN": "Guinée", "SN": "Sénégal"})

# Position de secours (centre du pays) si l'adresse IP ne donne pas de coordonnées.
COUNTRY_CENTERS = {
    "GN": (9.95, -9.70), "SN": (14.50, -14.45), "ML": (17.57, -4.00), "CI": (7.54, -5.55),
    "BF": (12.24, -1.56), "NE": (17.61, 8.08), "NG": (9.08, 8.68), "GH": (7.95, -1.02),
    "TG": (8.62, 0.82), "BJ": (9.31, 2.32), "GW": (11.80, -15.18), "GM": (13.44, -15.31),
    "SL": (8.46, -11.78), "LR": (6.43, -9.43), "MR": (21.01, -10.94), "CV": (16.00, -24.01),
    "ST": (0.19, 6.61), "KE": (-0.02, 37.91), "UG": (1.37, 32.29), "TZ": (-6.37, 34.89),
    "RW": (-1.94, 29.87), "BI": (-3.37, 29.92), "ET": (9.15, 40.49), "ER": (15.18, 39.78),
    "DJ": (11.83, 42.59), "SO": (5.15, 46.20), "SD": (12.86, 30.22), "SS": (6.88, 31.31),
    "EG": (26.82, 30.80), "LY": (26.34, 17.23), "TN": (33.89, 9.54), "DZ": (28.03, 1.66),
    "MA": (31.79, -7.09), "EH": (24.22, -12.89), "AO": (-11.20, 17.87), "CD": (-4.04, 21.76),
    "CG": (-0.23, 15.83), "GA": (-0.80, 11.61), "CM": (7.37, 12.35), "CF": (6.61, 20.94),
    "TD": (15.45, 18.73), "GQ": (1.65, 10.27), "ZA": (-30.56, 22.94), "MZ": (-18.67, 35.53),
    "ZW": (-19.02, 29.15), "ZM": (-13.13, 27.85), "BW": (-22.33, 24.68), "NA": (-22.96, 18.49),
    "MW": (-13.25, 34.30), "MG": (-18.77, 46.87), "MU": (-20.35, 57.55), "SC": (-4.68, 55.49),
    "KM": (-11.88, 43.87), "FR": (46.60, 2.40), "BE": (50.50, 4.47), "DE": (51.17, 10.45),
    "ES": (40.46, -3.75), "IT": (41.87, 12.57), "PT": (39.40, -8.22), "GB": (54.0, -2.0),
    "IE": (53.41, -8.24), "NL": (52.13, 5.29), "LU": (49.82, 6.13), "CH": (46.82, 8.23),
    "AT": (47.52, 14.55), "SE": (60.13, 18.64), "NO": (60.47, 8.47), "DK": (56.26, 9.50),
    "FI": (61.92, 25.75), "EE": (58.60, 25.01), "LV": (56.88, 24.60), "LT": (55.17, 23.88),
    "PL": (51.92, 19.15), "CZ": (49.82, 15.47), "SK": (48.67, 19.70), "HU": (47.16, 19.50),
    "SI": (46.15, 14.99), "HR": (45.10, 15.20), "BA": (43.92, 17.68), "RS": (44.02, 21.01),
    "ME": (42.71, 19.37), "MK": (41.61, 21.75), "AL": (41.15, 20.17), "BG": (42.73, 25.49),
    "RO": (45.94, 24.97), "MD": (47.41, 28.37), "GR": (39.07, 21.82), "CY": (35.13, 33.43),
    "MT": (35.94, 14.38), "IS": (64.96, -19.02), "UA": (48.38, 31.17), "BY": (53.71, 27.95),
    "RU": (61.52, 105.32), "TR": (38.96, 35.24), "AD": (42.55, 1.60), "MC": (43.75, 7.41),
    "AE": (23.42, 53.85), "SA": (23.89, 45.08), "QA": (25.35, 51.18), "KW": (29.31, 47.48),
    "BH": (26.03, 50.56), "OM": (21.51, 55.92), "YE": (15.55, 48.52), "JO": (30.59, 36.24),
    "LB": (33.85, 35.86), "SY": (34.80, 38.997), "IQ": (33.22, 43.68), "IR": (32.43, 53.69),
    "AZ": (40.14, 47.58), "GE": (42.32, 43.36), "AM": (40.07, 45.04), "AF": (33.94, 67.71),
    "PK": (30.38, 69.35), "IN": (20.59, 78.96), "BD": (23.68, 90.36), "NP": (28.39, 84.12),
    "LK": (7.87, 80.77), "TH": (15.87, 100.99), "VN": (14.06, 108.28), "KH": (12.57, 104.99),
    "LA": (19.86, 102.50), "MM": (21.91, 95.96), "ID": (-0.79, 113.92), "MY": (4.21, 101.98),
    "SG": (1.35, 103.82), "PH": (12.88, 121.77), "HK": (22.32, 114.17), "CN": (35.86, 104.20),
    "TW": (23.70, 120.96), "MN": (46.86, 103.85), "KP": (40.34, 127.51), "KR": (35.91, 127.77),
    "JP": (36.20, 138.25), "KZ": (48.02, 66.92), "UZ": (41.38, 64.59), "KG": (41.20, 74.77),
    "TJ": (38.86, 71.28), "TM": (38.97, 59.56), "AU": (-25.27, 133.78), "NZ": (-40.90, 174.89),
    "FJ": (-17.71, 178.07), "PG": (-6.31, 143.96), "US": (39.83, -98.58), "CA": (56.13, -106.35),
    "MX": (23.63, -102.55), "CO": (4.57, -74.30), "PE": (-9.19, -75.02), "VE": (6.42, -66.59),
    "EC": (-1.83, -78.18), "BO": (-16.29, -63.59), "PY": (-23.44, -58.44), "UY": (-32.52, -55.77),
    "CL": (-35.68, -71.54), "AR": (-38.42, -63.62), "BR": (-14.24, -51.93), "PA": (8.54, -80.78),
    "CR": (9.75, -83.75), "GT": (15.78, -90.23), "SV": (13.79, -88.90), "HN": (15.20, -86.24),
    "NI": (12.87, -85.21), "CU": (21.52, -77.78), "HT": (18.97, -72.29), "DO": (18.74, -70.16),
    "PR": (18.22, -66.59), "JM": (18.11, -77.30), "TT": (10.69, -61.22), "BB": (13.19, -59.54),
    "BS": (25.03, -77.40), "BZ": (17.19, -88.50), "GY": (4.86, -58.93), "SR": (3.92, -56.03),
    "GF": (3.93, -53.13),
}


def _pair(code, name=None):
    code = (code or "").strip().upper()
    if len(code) != 2 or not code.isalpha():
        return "", ""
    return code, (name or COUNTRY_NAMES.get(code) or code)


def country_from_timezone(zone):
    zone = (zone or "").strip()
    if not zone:
        return "", ""
    found = TIMEZONE_COUNTRY.get(zone)
    if found:
        return found
    city = zone.split("/")[-1]
    for key, value in TIMEZONE_COUNTRY.items():
        if key.split("/")[-1] == city:
            return value
    return "", ""


def _public_ip(ip):
    try:
        return ip_address((ip or "").strip()).is_global
    except ValueError:
        return False


def ip_geo(ip):
    """Interroge ip-api.com (gratuit, sans clé) : renvoie (code, pays, ville, latitude, longitude)."""
    if not _public_ip(ip):
        return "", "", "", None, None
    url = "http://ip-api.com/json/%s?fields=status,country,countryCode,city,lat,lon&lang=fr" % ip
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LineUp/1.0"})
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
    except Exception:
        return "", "", "", None, None
    if data.get("status") != "success":
        return "", "", "", None, None
    code, name = _pair(data.get("countryCode"), data.get("country"))
    city = (data.get("city") or "").strip()[:80]
    lat = data.get("lat")
    lon = data.get("lon")
    try:
        lat = float(lat)
        lon = float(lon)
    except (TypeError, ValueError):
        lat, lon = None, None
    return code, name, city, lat, lon


def country_from_ip(ip):
    code, name, _city, _lat, _lon = ip_geo(ip)
    return code, name


def _client_ip(request):
    ip = request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get("REMOTE_ADDR") or ""
    if not ip:
        ip = (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    return ip


def geo_from_request(request):
    """Renvoie (code ISO, nom du pays, ville, latitude, longitude).

    Le pays peut venir du fuseau horaire du téléphone ; la ville et les coordonnées
    (approximatives, au niveau de la ville, jamais GPS) viennent de l'adresse IP.
    """
    code, name = "", ""
    header = (request.META.get("HTTP_CF_IPCOUNTRY") or "").strip().upper()
    if header and len(header) == 2 and header.isalpha() and header not in ("XX", "T1"):
        code, name = _pair(header)
    if not code:
        zone = request.POST.get("fuseau") or request.GET.get("fuseau") or ""
        code, name = country_from_timezone(zone)
    ip_code, ip_name, ip_city, ip_lat, ip_lon = ip_geo(_client_ip(request))
    city, lat, lon = "", None, None
    if not code and ip_code:
        code, name, city, lat, lon = ip_code, ip_name, ip_city, ip_lat, ip_lon
    elif code and ip_code == code:
        city, lat, lon = ip_city, ip_lat, ip_lon
    if lat is None and code:
        center = COUNTRY_CENTERS.get(code)
        if center:
            lat, lon = center
    return code, name, city, lat, lon
