"""Konstanten der Reisekosten-Integration."""
DOMAIN = "reisekosten"

CONF_PERSON = "person"
CONF_ZONE = "zone"
CONF_NOTIFY = "notify_service"
CONF_COMPANY = "company"
CONF_NAME = "person_name"
CONF_STREET = "street"
CONF_CITY = "city"
CONF_CALENDARS = "calendars"
OPT_CALENDAR_REQUIRED = "calendar_required"   # nur bei passendem Kalendertermin nachfragen
CONF_EMPLOYMENT = "employment"                # self_employed | employee | both
CONF_CHART = "chart"                          # skr03 | skr04 | custom
CONF_WORK_ZONE = "work_zone"                  # Arbeitsstätte (Zone), nur für Angestellte
CONF_ODOMETER = "odometer"                    # Kilometerzähler-Sensor für den Kilometer-Vorschlag
EMPLOYMENT_OPTIONS = ("self_employed", "employee", "both")
CHART_OPTIONS = ("skr03", "skr04", "custom")
ACTIVITY_SELF, ACTIVITY_EMPLOYEE = "self", "employee"
CONF_ASK_FOREIGN = "ask_foreign_trips"           # nach dem Land fragen (Auslandsreisen)
CONF_GEO_SENSOR = "geo_sensor"                # Standort-Sensor (Companion-App „Geocoded Location“) für Ländervorschläge
CONF_CHECK_FRIST = "check_three_month_rule"   # Dreimonatsfrist prüfen (Standard: an)
CONF_ASK_HOTEL = "ask_hotel_costs"            # Hotelkosten (laut Beleg) bei Übernachtungen erfragen
# Standardkonten je Kontenrahmen und Tätigkeit: Verpflegungsmehraufwand / Fahrtkosten / Übernachtung
ACCOUNT_TABLE = {
    "skr03": {ACTIVITY_SELF: ("4674", "4673", "4676"), ACTIVITY_EMPLOYEE: ("4664", "4663", "4666")},
    "skr04": {ACTIVITY_SELF: ("6674", "6673", "6680"), ACTIVITY_EMPLOYEE: ("6664", "6663", "6660")},
}

# Optionen
OPT_RULES = "rules"
OPT_ACCOUNTS = "accounts"
OPT_UPLOAD_ONEDRIVE = "upload_onedrive"
OPT_REMINDER_HOURS = "reminder_hours"             # Abstand der ersten Erinnerungen (0 = keine Erinnerung)
OPT_REMINDER_COUNT = "reminder_count"             # so viele Erinnerungen im kurzen Abstand
OPT_REMINDER_LATER_HOURS = "reminder_later_hours"  # danach dieser Abstand, bis die Frage beantwortet ist (0 = Schluss)
OPT_AUTO_YEAR_EXPORT = "auto_year_export"           # Jahresübersicht des Vorjahres automatisch im Januar erstellen
OPT_QUESTION_DELAY = "question_delay_minutes"      # Wartezeit nach der Rückkehr bis zur ersten Frage (0 = sofort)
DEFAULT_QUESTION_DELAY_MINUTES = 15
DEFAULT_REMINDER_HOURS = 3
DEFAULT_REMINDER_COUNT = 3
DEFAULT_REMINDER_LATER_HOURS = 24
STAYS_IMPORT_DELAY_SECONDS = 90                   # Kalenderimport nach dem Start (Kalender sollen geladen sein)
STAYS_LOOKBACK_MONTHS = 12
REMINDER_CHECK_SECONDS = 300                      # so oft wird auf fällige Erinnerungen geprüft
ONEDRIVE_FOLDER = "Reisekosten"        # Unterordner im App-Ordner von OneDrive
OPT_OUTPUT_DIR = "output_dir"       # leer = <config>/www/reisekosten
ACC_PER_DIEM = "account_per_diem"
ACC_KM = "account_km"
ACC_LODGING = "account_lodging"
ACC_CONTRA = "account_contra"
ACC_PAYMENT = "payment"

DEFAULT_ZONE = "zone.home"
OUTPUT_SUBDIR = ("reisekosten",)               # <config>/reisekosten - NICHT unter www (dort wäre es öffentlich)
EXPORT_VIEW_URL = "/api/reisekosten/export/{filename}"  # Monats-/Jahresübersichten, ebenfalls nur mit Anmeldung/Signatur
PDF_VIEW_URL = "/api/reisekosten/pdf/{number}"  # nur mit Anmeldung bzw. signiertem Link abrufbar
PROOF_VIEW_URL = "/api/reisekosten/nachweis/{number}"  # Nachweis zur Dreimonatsfrist, ebenso geschützt
ARRIVAL_DEBOUNCE_SECONDS = 180                # so lange muss die Person "zuhause" sein
STORAGE_KEY = f"{DOMAIN}.data"
STORAGE_VERSION = 1
ACTION_PREFIX = "RK_"
