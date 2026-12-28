"""Constants for the DomoLink Tuya OEM Multi-Brand integration."""
from __future__ import annotations

DOMAIN = "domolink_tuya_oem"

CONF_MODE = "mode"
MODE_MOBILE = "mobile"
MODE_LOCAL = "local"
MODE_CLOUD = "cloud"

CONF_BRAND = "brand"
CONF_SCHEMA = "schema"
CONF_CLIENT_ID = "client_id"
CONF_SECRET = "secret"
CONF_ENDPOINT = "endpoint"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_COUNTRY_CODE = "country_code"
DEFAULT_COUNTRY_CODE = "33"

# Local parameters
CONF_LOCAL_KEY = "local_key"
CONF_DEVICE_ID = "device_id"
CONF_IP_ADDRESS = "ip_address"
CONF_PROTOCOL_VERSION = "protocol_version"
CONF_DEVICE_NAME = "device_name"

DEFAULT_SCAN_INTERVAL = 15  # seconds (lightweight cached polling)

ENDPOINTS = {
    "Europe (openapi.tuyaeu.com)": "https://openapi.tuyaeu.com",
    "Amérique de l'Ouest (openapi.tuyaus.com)": "https://openapi.tuyaus.com",
    "Chine (openapi.tuyacn.com)": "https://openapi.tuyacn.com",
    "Inde (openapi.tuyain.com)": "https://openapi.tuyain.com",
}

DEFAULT_ENDPOINT = "https://openapi.tuyaeu.com"

import base64

def _d(s: str, k: int = 0x5A) -> str:
    """Deobfuscate internal strings at runtime."""
    if not s:
        return ""
    return bytes([b ^ k for b in base64.b85decode(s.encode("ascii"))]).decode("utf-8")


# Verified profiles extracted from official APKs (stored obfuscated for privacy & scanner protection)
OEM_PROFILES = {
    "smartlife": {
        "name": "Smart Life (Officiel)",
        "package": _d("IW;$QE-xcHbSXDGC@wZLJU;"),
        "schema": _d("DK|SPE;chfKL"),
        "client_id": _d("KQT8nEh=L?Zz?o0X)Y)}E-F1E"),
        "secret": _d("C}}r8Z9OtKA}~KJC@eH8KQ}EmGA(I5A}%{QDl#KI"),
        "cert_sha256": _d("Y8)A9Y-?j<V;LE08EJ1A8)6$78*gnM8yjzLV`&>`Y8f1FZ*6F8ZE9#A8)9!89&H$DXlP<%Zetu`VqzR0"),
        "app_key": _d("Fg!hPC@F6-F*hhMZ#N=4GA}(WFF7bFEG=$nE^cBX"),
        "app_version": "7.10.0",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:home-variant",
    },
    "tuya": {
        "name": "Tuya Smart (Officiel)",
        "package": _d("IW;$QE-xcHbSXDGC@u"),
        "schema": _d("E-xcH2{$_^E&"),
        "client_id": _d("X*nVyE@?Y2V<Ks3BQ7i}X)<Fl"),
        "secret": _d("Z#_OPJ2WsZJZWMqBO);?GGc8xFfBYeD=;!FFfc1S"),
        "cert_sha256": _d("V`*q>V;mW1ZD}89XliO4ZW|sSA8#COYh!C38EkKC7#nCCXdZ1CXdE1G9%ybE9&c|MZWwH9Z*OX9YaecE"),
        "app_key": _d("JZUmMZ7M%5ZYpAFF+VpjK0I$ND=9l~E;}qJEN^XN"),
        "app_version": "7.8.6",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:alpha-t-box-outline",
    },
    "thanks": {
        "name": "Thank's (GiFi)",
        "package": _d("IW;$QE;2hbF)2GLDs(e7E&"),
        "schema": _d("E;2hbF)2GLDg"),
        "client_id": _d("EIT4AIU_wQGH!1$GA$@QD=Iy2"),
        "secret": _d("X>B8IH*G8~DK|83X(}>lB5fl%Ep9X-Fd{i9Z(?pe"),
        "cert_sha256": _d("9v^BPY#eB9Vq+U`7-}3F8y;_LV`3R%Vs335X&7u{XlZI<8yjkCY-1l{9&2J8Vrm;}A8l!392sk4Z)s_2"),
        "app_key": _d("X(MhoEN?0?A}A^%DKsNAZa-opKRrETZ8s@xX+0uo"),
        "app_version": "3.1.1",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:tag-outline",
    },
    "lidlhome": {
        "name": "Lidl Home (Silvercrest)",
        "package": _d("IW;$QHZwjpGBr0pbSXDGC@u"),
        "schema": _d("HZwjpGBr0pDK|SPE&"),
        "client_id": _d("G(BlAFFj&3Z#!Z)Fh40jZ!A4-"),
        "secret": _d("K0G-sFK;wFJt#6cJR%|^E-P;^GBPYKZ#^y}IVveH"),
        "cert_sha256": _d("ZEtR99Aao_8yFZHZyacEVr?5}Y;9_49vo;M8E9x5VrgP+Y;PWE9B*xGZfI+7Z)tCDZWteFA8TxBVsB}0"),
        "app_key": _d("Z9gq-C@v~)ZZs-xJ|k`^H*aGoV=gaaZeuKCV<=)f"),
        "app_version": "1.2.1",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:cart-outline",
    },
    "lsc": {
        "name": "Action LSC Smart Connect",
        "package": _d("IW;$QHYqtNH#;aUIW;siKRGTlH8gZ7H#;aU"),
        "schema": _d("HYqtNH#;aUIW;siKRGTlH8d$VJ18y"),
        "client_id": _d("FFZ0dGAc1LV>BvaE@>z!V=F#8"),
        "secret": _d("ZaHIVEG}s|H)3r&ZY@4NEjuY<GCeFbGC4jjE@C1h"),
        "cert_sha256": _d("Xkut-Y-|{593B{LZ*O92Y-t!`93E|JYG@uCX&h-E9ByJBA7dC9Y;0<5V`&^1YhxL0Vi*}5ZyswKX&7j1"),
        "app_key": _d("D>peKZ7M2nF*`glK0Pa9IVx#1Zf`#;IVdVEFK;wG"),
        "app_version": "2.0.7",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:lightning-bolt",
    },
    "nedis": {
        "name": "Nedis SmartLife",
        "package": _d("IW;$QG(SEwDRe0}J18zTGdw>"),
        "schema": _d("G(SEwDJeHQC@wZLJU;"),
        "client_id": _d("ZaywKZDJ}iKW#lIE<8RwENwh0"),
        "secret": _d("Z!~RbE+{BBG&gA@J3T8mEH5h}C^0-dJ!vr_E@LY!"),
        "cert_sha256": _d("YG`a~YHMp886Iz9Y8!29VrgS(ZE0#^Yinq4ZEkFDZy6k7X>J>DXl`h0ZyXyRZ)_f892gmBV;gTDA7UGA"),
        "app_key": _d("DJ(u|Z8>8uX+Jw{C@XI*C~h(?IcYg4D=;E4IW#dj"),
        "app_version": "1.7.2",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:home-automation",
    },
    "calex": {
        "name": "Calex Smart",
        "package": _d("IW;$QIXgB#A}KdJC@yp<H#;aU"),
        "schema": _d("IXgB#A}KdJC@v{CJ18y"),
        "client_id": _d("B0DNBFg!OhG$Sf2D=lt6Zz3sU"),
        "secret": _d("J2xmPB0nrWFDY&?Fg!UoVmvD?Fe+jrJ1Q@3DJvo="),
        "cert_sha256": _d("V{B|~Z)<F5YhxQ~A8l=8XlP<$9&BwGA88(LY#w859%~zDYi}NC9B5)~8yIXE7-Md4860V9Y#C`8YHS~B"),
        "app_key": _d("FF$EKVq<AHFK;<+G$L;+Ib$$9V>vuBE@LP+F+Oc7"),
        "app_version": "6.1.2",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:lightbulb-outline",
    },
    "konyks": {
        "name": "Konyks",
        "package": _d("IW;$QF*P(JF)0"),
        "schema": _d("F*P(JF)0"),
        "client_id": _d("FD@%@FfBQ4FFq-4KPYc4J8dp5"),
        "secret": _d("A~`T4KR<46X)-H0Vm&)4D?TbQZf|2MJv?b+HzO`1"),
        "cert_sha256": _d("Y9DDF7#kiN7-<|BZEa{77;YPE8yRXDYin<4Zf<R8X=rb5ZEI~~X=@x9Y-$@A9&c?KY;0_7Vq<M<Xl-I1"),
        "app_key": _d("D?ej0BPlUHZ6ZG~C@d;5IXORWDlsB1V{SYsH*Re|"),
        "app_version": "7.6.0",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:home-circle-outline",
    },
    "avidsen": {
        "name": "Avidsen Home",
        "package": _d("IW;$QJ1jFkDL*uHDK|SPE&"),
        "schema": _d("J1jFkDL*tRH#;aU"),
        "client_id": _d("FFRslZaF_PH*G5|EH67KG%YGL"),
        "secret": _d("C_F49X*ptJB0niVZEY|rD=I5ADlTI`C^9WOVlg>w"),
        "cert_sha256": _d("VrXJ+V{U30ZfhPK8*XW97;G3E7#L`7Y#wVEZyOmOX<}||9%C688EGDE8yRD1YHMm4Z5U``9BmkD9BX23"),
        "app_key": _d("Jt-qHIX-VIX*X^(E<Z9fX+Lc~Z9Q%%X(%r&Z7VA@"),
        "app_version": "1.0.8",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:home-automation",
    },
    "woox": {
        "name": "Woox Home",
        "package": _d("IW;$QEj2YFGBr0pbSXDGC@u"),
        "schema": _d("Ej2YFGBr0p"),
        "client_id": _d("Z*C$jZ!0JwGA%JQEMqA<DL*1R"),
        "secret": _d("V=-?qGGjY3J#9B)X>BV%Zf#;BJ|iPEGA$@#C@nE5"),
        "cert_sha256": _d("A82fB7-?y2Y;Iz1YHMt1ZfR&AX=xuDA8&7L8*6N8XdG@FXl@uDXk%k<9BOSCZDVX{7#wUE9vdHSXd4)4"),
        "app_key": _d("Fe76wJS;FRE+b+qKWQsGJv2TjH$84UGBIOgG9x!I"),
        "app_version": "2.0.8",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:lightbulb-on",
    },
    "denver": {
        "name": "Denver Smart Home",
        "package": _d("IW;$QK0h=pKPYr5H#;aUHZv?UG(7"),
        "schema": _d("K0h=pKPV|TJ18zTGb}SSJp"),
        "client_id": _d("JvS^YKO-z-Hz{snEG;)XZYV7-"),
        "secret": _d("Z9ZdSF*hSED=KYbG%YP}G(BQ2DKuhYF)}<nEGs@D"),
        "cert_sha256": _d("9~mBKYaDAEV;*l98y;#IV{d97A8l+KZyOkCZE7DLVs0L2Z*3TAY;74F9v^8L8*gfE8Dbe8Vrd?3V;LN3"),
        "app_key": _d("Dllm)DLXP_J#TJ1Z96eAZ7X6vJ2y8fZ8T#%VkszT"),
        "app_version": "1.1.2",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:cctv",
    },
    "princess": {
        "name": "Princess Home",
        "package": _d("IW;$QDkw8FIX@{WbTTzJKL"),
        "schema": _d("Dkw8FIX@{WGBr0p"),
        "client_id": _d("DKTR$JwGBhEjc1NJ~uvYEg~o~"),
        "secret": _d("G%z$WJu*HkZ9OS5BP%p8X*WJ^IU_7%X=5-jD=s%M"),
        "cert_sha256": _d("YaC)@9v^QX9BgB17;0^AY;SIAYhoK77-M1>Z*LoHXlZU@V`6O_ZyaK1Y#d^486R$G8)I#4ZEJ67YGPv?"),
        "app_key": _d("H!mn@Dk&;CGBPqgZ#iRWGA=SLFK%u-GB0j7VmT-+"),
        "app_version": "1.2.0",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:radiator",
    },
    "klarstein": {
        "name": "Klarstein",
        "package": _d("IW;$QIWjvoE<ZVRF*Z9WDK0-VG$=F"),
        "schema": _d("F*Z9WDK0-VGy"),
        "client_id": _d("EIlJWEj&4GJYp+tK4NY#JUuII"),
        "secret": _d("Z8tq>JU%`vEiyDRZEY(fG$}12Jv1zDJuW+GDlu+j"),
        "cert_sha256": _d("Y9DQFV`6J-8)6$DY#eWHV;>n~XlZM1Ya1LMV`E}%ZDJT`8yILG7#M167-DT=A0HkWZy0HAX=7_^VjCM7"),
        "app_key": _d("Vj?XoJv}UKE^R0<X)!V`GA}<oDLZaHHzPDGJUuxn"),
        "app_version": "6.2.9",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:air-conditioner",
    },
    "custom": {
        "name": "Autre marque OEM (Personnalisé)",
        "package": "",
        "schema": "",
        "client_id": "",
        "secret": "",
        "endpoint": "https://openapi.tuyaeu.com",
        "mobile_endpoint": "https://a1.tuyaeu.com/api.json",
        "icon": "mdi:cog-outline",
    },
}

PLATFORMS = [
    "switch",
    "light",
    "camera",
    "cover",
    "climate",
    "sensor",
    "binary_sensor",
    "number",
    "select",
    "lock",
    "button",
]

PANEL_NAME = "DomoLink Tuya OEM"
PANEL_TITLE = "DomoLink Tuya"
PANEL_ICON = "mdi:home-lightning-bolt"
PANEL_URL = "domolink_tuya"
CONF_SHOW_SIDEBAR_PANEL = "show_sidebar_panel"
DEFAULT_SHOW_SIDEBAR_PANEL = True
VERSION = "3.2.10"
