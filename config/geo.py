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
    return code, name, city, lat, lon
