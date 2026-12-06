import streamlit as st
import requests
import re
import html
import time
from streamlit.components.v1 import html as component_html

from supabase import create_client
from datetime import datetime, timezone, timedelta

# ==========================================
# UYGULAMA AYARLARI
# ==========================================

st.set_page_config(
    page_title="Akademik Kitaplığım",
    page_icon="📚",
    layout="wide"
)

# Mobil görünüm: Streamlit menüsü ve araç çubuğu korunur.
st.markdown("""
<style>
@media (max-width: 768px) {
  [data-testid="stMainBlockContainer"], [data-testid="stAppViewBlockContainer"] {
    padding-top: 3.5rem;
    padding-left: 1rem;
    padding-right: 1rem;
    padding-bottom: 2rem;
  }
  [data-testid="stMain"] h1 {font-size: 1.75rem; line-height: 1.25; padding-bottom: .25rem;}
  [data-testid="stMain"] [data-testid="stVerticalBlock"] {gap: .65rem;}
  [data-testid="stExpander"] summary {padding: .55rem .7rem;}
  [data-testid="stExpander"] summary p {overflow-wrap: anywhere; line-height: 1.4;}
  .kitap-kunye {line-height: 1.45; font-size: .95rem;}
  .kitap-kunye div {margin-bottom: .2rem;}
}
.kitap-kunye {overflow-wrap: anywhere;}
.kitap-metin {white-space: pre-wrap; overflow-wrap: anywhere; max-height: 16rem;
  overflow-y: auto; padding: .75rem; border: 1px solid currentColor;
  border-radius: .5rem; color: inherit; line-height: 1.5;}
.kitap-metin:focus-visible {outline: 2px solid currentColor; outline-offset: 2px;}
</style>
""", unsafe_allow_html=True)

st.title("📚 Akademik Kitaplığım")

# ==========================================
# SUPABASE BAĞLANTISI
# ==========================================

try:
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_PUBLISHABLE_KEY"]

except (KeyError, FileNotFoundError):
    st.error("Supabase bağlantısı yapılandırılmadı.")
    st.stop()

if "sb" not in st.session_state:
    st.session_state.sb = create_client(url, key)

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

sb = st.session_state.sb

# ==========================================
# KULLANICI GİRİŞİ
# ==========================================

OTURUM_SURESI = 15 * 60


def oturum_gecerli():
    son = st.session_state.get("son_etkinlik")
    return bool(st.session_state.get("logged_in") and son is not None
                and time.monotonic() - son < OTURUM_SURESI)


def oturumu_kapat(mesaj=None):
    try:
        sb.auth.sign_out()
    except Exception:
        pass
    finally:
        st.session_state.clear()
        if mesaj:
            st.session_state["oturum_mesaji"] = mesaj
    st.rerun()


if st.session_state.logged_in and not oturum_gecerli():
    oturumu_kapat("15 dakika işlem yapılmadığı için oturumunuz sona erdi.")

if not st.session_state.logged_in:
    mesaj = st.session_state.get("oturum_mesaji")
    if mesaj:
        st.warning(mesaj)

    st.info(
        "Bu katalog kişisel kullanıma özeldir. "
        "Devam etmek için giriş yapın."
    )

    with st.form("login"):

        email = st.text_input("E-posta")

        password = st.text_input(
            "Şifre",
            type="password"
        )

        submit = st.form_submit_button(
            "Giriş yap",
            use_container_width=True
        )

    if submit:

        try:

            response = sb.auth.sign_in_with_password({
                "email": email.strip(),
                "password": password
            })

            if response.user and response.session:
                st.session_state.pop("oturum_mesaji", None)
                st.session_state.logged_in = True
                st.session_state.son_etkinlik = time.monotonic()
                st.rerun()

            else:
                st.error("Giriş yapılamadı.")

        except Exception as e:
            st.error(
                f"Giriş hatası: {type(e).__name__}"
            )
            st.caption("İşlem başarısız oldu. Bilgileri ve bağlantınızı kontrol edin.")

    st.stop()

# ==========================================
# OTURUM KONTROLÜ
# ==========================================

try:
    user_response = sb.auth.get_user()
except Exception:
    # Geçici bağlantı hatasında erişimi durdur, oturumu hemen silme.
    st.error("Oturum doğrulanamadı. Bağlantınızı kontrol edip tekrar deneyin.")
    st.button("Tekrar dene")
    if st.button("Yeniden giriş yap"):
        oturumu_kapat()
    st.stop()

if not user_response.user:
    oturumu_kapat("Oturum doğrulanamadı. Lütfen yeniden giriş yapın.")

user_id = user_response.user.id
st.session_state.son_etkinlik = time.monotonic()

# ==========================================
# GENEL YARDIMCI FONKSİYONLAR
# ==========================================

def temizle(value):

    return str(value).strip() if value is not None else ""


def bos_ise_null(value):

    return temizle(value) or None


def turkce_normalize(value):

    return (
        temizle(value)
        .replace("İ", "i")
        .replace("I", "ı")
        .casefold()
    )


# ==========================================
# ISBN FONKSİYONLARI
# ==========================================

def isbn_temizle(isbn):

    return re.sub(
        r"[\s-]+",
        "",
        temizle(isbn)
    ).upper()


def isbn_gecerli_mi(isbn):

    isbn = isbn_temizle(isbn)

    if len(isbn) == 10:

        if not isbn[:9].isdigit():
            return False

        if not (
            isbn[-1].isdigit()
            or isbn[-1] == "X"
        ):
            return False

        toplam = 0

        for i, karakter in enumerate(isbn):

            rakam = (
                10 if karakter == "X"
                else int(karakter)
            )

            toplam += (10 - i) * rakam

        return toplam % 11 == 0

    elif len(isbn) == 13:

        if not isbn.isdigit():
            return False

        if not isbn.startswith(("978", "979")):
            return False

        toplam = sum(
            int(rakam) * (1 if i % 2 == 0 else 3)
            for i, rakam in enumerate(isbn)
        )

        return toplam % 10 == 0

    return False


def isbn13_donustur(isbn):

    isbn = isbn_temizle(isbn)

    if not isbn_gecerli_mi(isbn):
        return None

    if len(isbn) == 13:
        return isbn

    temel = "978" + isbn[:9]

    toplam = sum(
        int(rakam) * (1 if i % 2 == 0 else 3)
        for i, rakam in enumerate(temel)
    )

    kontrol = (10 - toplam % 10) % 10

    return temel + str(kontrol)


def isbn10_donustur(isbn):

    isbn = isbn_temizle(isbn)

    if not isbn_gecerli_mi(isbn):
        return None

    if len(isbn) == 10:
        return isbn

    if not isbn.startswith("978"):
        return None

    temel = isbn[3:12]

    toplam = sum(
        (10 - i) * int(rakam)
        for i, rakam in enumerate(temel)
    )

    kontrol = (11 - toplam % 11) % 11

    son = "X" if kontrol == 10 else str(kontrol)

    return temel + son


# ==========================================
# VERİTABANI FONKSİYONLARI
# ==========================================

# ==========================================
# DIŞA AKTARMA (3.7)
# ==========================================

AKTARIM_ALANLARI = {
    "excel_sira_no": "Excel sıra no", "baslik": "Başlık", "yazar": "Yazar",
    "isbn": "ISBN", "yayin_turu": "Yayın türü", "yayinevi": "Yayınevi",
    "yayin_yili": "Yayın yılı", "yayin_yeri": "Yayın yeri", "baski": "Baskı",
    "cilt": "Cilt", "sayi": "Sayı", "sayfa_araligi": "Sayfa aralığı",
    "doi": "DOI", "kaynak_yayin": "Kaynak yayın", "raf_no": "Raf no",
    "durum": "Durum", "okunma_durumu": "Okunma durumu",
    "koleksiyon_durumu": "Koleksiyon durumu", "icindekiler": "İçindekiler",
    "sozcuk_dizini": "Sözcük dizini", "anahtar_kelimeler": "Anahtar kelimeler",
    "notlar": "Kişisel notlar", "id": "Kayıt ID", "kullanici_id": "Kullanıcı ID",
    "olusturulma_tarihi": "Oluşturulma tarihi", "guncellenme_tarihi": "Güncellenme tarihi"
}

def aktarim_alanlari(kayitlar):
    return list(AKTARIM_ALANLARI) + sorted({k for b in kayitlar for k in b} - set(AKTARIM_ALANLARI))

def json_yedek(kayitlar, zaman=None):
    import json
    return json.dumps({"format_surumu": 1, "tablo": "kitaplar", "kayit_sayisi": len(kayitlar),
                       "yedek_tarihi": (zaman or yedek_zamani()).isoformat(), "uygulama_surumu": "3.9.4", "kayitlar": kayitlar},
                      ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")

def csv_aktar(kayitlar):
    import csv
    from io import StringIO
    alanlar = aktarim_alanlari(kayitlar)
    dosya = StringIO(newline="")
    yazar = csv.writer(dosya, delimiter=";", quoting=csv.QUOTE_ALL)
    yazar.writerow([AKTARIM_ALANLARI.get(k, k) for k in alanlar])
    def guvenli(v):
        if isinstance(v, str) and (v.lstrip().startswith(("=", "+", "-", "@")) or v.startswith(("\t", "\r", "\n"))):
            return "'" + v
        return v
    for b in kayitlar:
        yazar.writerow([guvenli(b.get(k)) for k in alanlar])
    return dosya.getvalue().encode("utf-8-sig")

def excel_aktar(kayitlar, zaman=None):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    alanlar = aktarim_alanlari(kayitlar)
    wb = Workbook()
    ws = wb.active
    ws.title = "Yayınlar"
    ws.append([AKTARIM_ALANLARI.get(k, k) for k in alanlar])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="24476A")
    uzun = {"icindekiler", "sozcuk_dizini", "anahtar_kelimeler", "notlar"}
    for i, k in enumerate(alanlar, 1):
        ws.column_dimensions[get_column_letter(i)].width = 55 if k in uzun or k == "baslik" else 24
    for satir, b in enumerate(kayitlar, 2):
        for sutun, k in enumerate(alanlar, 1):
            v = b.get(k)
            if v is None:
                continue
            if k not in {"excel_sira_no", "yayin_yili"} or not isinstance(v, (int, float)):
                v = str(v)
                if len(v.encode("utf-16-le")) // 2 > 32767 or ILLEGAL_CHARACTERS_RE.search(v):
                    raise ValueError("Excel hücre sınırı veya desteklenmeyen karakter: " + k + ". Kayıpsız JSON yedeğini kullanın.")
                c = ws.cell(satir, sutun, v)
                c.data_type = "s"
                c.number_format = "@"
            else:
                c = ws.cell(satir, sutun, v)
            c.alignment = Alignment(vertical="top", wrap_text=True)
        ws.row_dimensions[satir].height = 42
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    bilgi = wb.create_sheet("Aktarım bilgileri")
    for satir in [("Oluşturulma zamanı", (zaman or yedek_zamani()).isoformat()), ("Uygulama sürümü", "3.9.4"), ("Yayın sayısı", len(kayitlar))]:
        bilgi.append(satir)
    bilgi.column_dimensions["A"].width = 28
    bilgi.column_dimensions["B"].width = 40
    out = BytesIO()
    wb.save(out)
    return out.getvalue()

def yedek_zamani():
    return datetime.now(timezone(timedelta(hours=3)))


def yedek_kaydi(dosya_turu, dosya_adi, yayin_sayisi):
    if not oturum_gecerli():
        return
    try:
        sb.table("yedekleme_gecmisi").insert({
            "kullanici_id": user_id, "dosya_turu": dosya_turu,
            "dosya_adi": dosya_adi, "yayin_sayisi": yayin_sayisi,
            "uygulama_surumu": "3.9.4"
        }).execute()
        st.session_state.pop("yedek_kayit_hatasi", None)
    except Exception:
        st.session_state["yedek_kayit_hatasi"] = True


def excel_indirme(kayitlar, anahtar, ad, zaman=None, tam_yedek=False):
    zaman = zaman or yedek_zamani()
    try:
        veri = excel_aktar(kayitlar, zaman)
    except Exception as e:
        st.error("Excel dosyası hazırlanamadı: " + str(e))
        return
    dosya = ad + ".xlsx"
    if not tam_yedek:
        dosya = ad + "_" + zaman.strftime("%Y-%m-%d_%H-%M-%S") + ".xlsx"
    st.download_button("Excel (.xlsx) indir", veri, dosya,
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=anahtar,
                       on_click=yedek_kaydi if tam_yedek else "rerun",
                       args=("XLSX", dosya, len(kayitlar)) if tam_yedek else None)


def kitaplari_getir():

    kitaplar = []
    baslangic = 0
    sayfa_boyutu = 500

    while True:

        result = (
            sb.table("kitaplar")
            .select("*")
            .eq("kullanici_id", user_id)
            .order("baslik")
            .order("id")
            .range(
                baslangic,
                baslangic + sayfa_boyutu - 1
            )
            .execute()
        )

        grup = result.data or []

        kitaplar.extend(grup)

        if len(grup) < sayfa_boyutu:
            break

        baslangic += sayfa_boyutu

    return kitaplar


def kitap_filtrele(kitaplar, sorgu, alanlar):

    kelimeler = turkce_normalize(sorgu).split()

    if not kelimeler:
        return kitaplar

    return [
        kitap
        for kitap in kitaplar
        if all(
            kelime in turkce_normalize(
                " ".join(
                    temizle(kitap.get(alan))
                    for alan in alanlar
                )
            )
            for kelime in kelimeler
        )
    ]


def kitap_etiketi(kitap):

    parcalar = [
        temizle(kitap.get("baslik")) or "Başlıksız",
        temizle(kitap.get("yazar")) or "Yazar belirtilmemiş"
    ]

    for alan in [
        "yayinevi",
        "yayin_yili",
        "cilt",
        "sayi"
    ]:

        if kitap.get(alan):
            parcalar.append(
                temizle(kitap[alan])
            )

    if kitap.get("excel_sira_no") is not None:

        parcalar.append(
            f"Excel: {kitap['excel_sira_no']}"
        )

    else:

        parcalar.append(
            f"Kayıt: {str(kitap['id'])[:8]}"
        )

    return " — ".join(parcalar)


def isbn_eslesmeleri(isbn, haric_id=None):

    hedef = isbn13_donustur(isbn)

    if not hedef:
        return []

    eslesmeler = []

    for kitap in kitaplari_getir():

        if kitap.get("id") == haric_id:
            continue

        mevcut_isbn = isbn13_donustur(
            kitap.get("isbn")
        )

        if mevcut_isbn == hedef:
            eslesmeler.append(kitap)

    return eslesmeler


# ==========================================
# OPEN LIBRARY API
# ==========================================

OPEN_LIBRARY = "https://openlibrary.org"


@st.cache_data(ttl=86400, show_spinner=False)
def open_library_json(path):

    if not path.startswith("/"):
        raise ValueError("Geçersiz API yolu.")

    response = requests.get(
        OPEN_LIBRARY + path,
        timeout=15,
        headers={
            "Accept": "application/json",
            "User-Agent": "AkademikKitapligim/3.5"
        }
    )

    if response.status_code == 404:
        return None

    response.raise_for_status()

    return response.json()


def open_library_yazar(yazar_key):

    if not re.fullmatch(
        r"/authors/OL\d+A",
        temizle(yazar_key)
    ):
        return ""

    veri = open_library_json(
        yazar_key + ".json"
    )

    if not veri:
        return ""

    return temizle(
        veri.get("name")
        or veri.get("personal_name")
    )


def yayin_yili_bul(tarih):

    eslesme = re.search(
        r"\b(?:1[0-9]{3}|20[0-9]{2}|21[0-9]{2}|2200)\b",
        temizle(tarih)
    )

    if eslesme:
        return int(eslesme.group())

    return None


def open_library_isbn_sorgula(isbn):

    isbn = isbn_temizle(isbn)

    if not isbn_gecerli_mi(isbn):
        raise ValueError("ISBN numarası geçersiz.")

    adaylar = list(dict.fromkeys(
        aday
        for aday in [
            isbn,
            isbn13_donustur(isbn),
            isbn10_donustur(isbn)
        ]
        if aday
    ))

    veri = None

    for aday in adaylar:

        veri = open_library_json(
            f"/isbn/{aday}.json"
        )

        if veri:
            break

    if not veri:
        return None

    # Dönen kaydın ISBN eşleşmesini kontrol et

    hedef = isbn13_donustur(isbn)

    kaynak_isbnler = (
        (veri.get("isbn_10") or [])
        + (veri.get("isbn_13") or [])
    )

    if not any(
        isbn13_donustur(numara) == hedef
        for numara in kaynak_isbnler
    ):
        raise ValueError(
            "Kaynak kaydının ISBN eşleşmesi doğrulanamadı."
        )

    # Yazar adlarını getir

    yazarlar = []
    yazar_uyarisi = False

    for yazar in veri.get("authors") or []:

        yazar_key = yazar.get("key")

        if not yazar_key:
            yazar_uyarisi = True
            continue

        try:

            ad = open_library_yazar(yazar_key)

            if ad and ad not in yazarlar:
                yazarlar.append(ad)

            elif not ad:
                yazar_uyarisi = True

        except (
            requests.RequestException,
            ValueError
        ):
            yazar_uyarisi = True

    # Yayınevi ve yayın yeri

    yayinevleri = [
        temizle(x)
        for x in veri.get("publishers") or []
        if temizle(x)
    ]

    yayin_yerleri = [
        temizle(x)
        for x in veri.get("publish_places") or []
        if temizle(x)
    ]

    # Bibliyografik sonuç

    return {
        "isbn": isbn,
        "baslik": temizle(
            veri.get("full_title")
            or veri.get("title")
        ),
        "yazar": ", ".join(yazarlar),
        "yayinevi": (
            yayinevleri[0]
            if yayinevleri else ""
        ),
        "yayin_yeri": (
            yayin_yerleri[0]
            if yayin_yerleri else ""
        ),
        "yayin_yili": yayin_yili_bul(
            veri.get("publish_date")
        ),
        "baski": temizle(
            veri.get("edition_name")
        ),
        "yayin_turu": "Kitap",
        "sayfa_sayisi": veri.get(
            "number_of_pages"
        ),
        "alternatif_yayinevleri": yayinevleri,
        "yazar_uyarisi": yazar_uyarisi,
        "kaynak_key": veri.get("key"),
        "kaynak_tarih": veri.get("publish_date")
    }


# ==========================================
# KİTAP EKLEME VE DÜZENLEME FORMU
# ==========================================

def kitap_formu(kitap=None, oneriler=None):

    kitap = kitap or {}

    duzenleme = bool(kitap.get("id"))
    form_verisi = {**kitap, **(oneriler or {})}

    durumlar = [
        "Kaydedildi",
        "Tarandı",
        "Tarandı ve ihraç edildi"
    ]

    mevcut_durum = (
        kitap.get("durum") or "Kaydedildi"
    )

    if mevcut_durum not in durumlar:
        durumlar.append(mevcut_durum)

    form_key = (
        f"edit_{kitap['id']}_{st.session_state.get('edit_version', 0)}"
        if duzenleme
        else f"add_book_{st.session_state.get('form_version', 0)}"
    )

    def metin_alani(etiket, alan):

        return st.text_input(
            etiket,
            value=temizle(form_verisi.get(alan)),
            key=f"{form_key}_{alan}"
        )

    def uzun_metin(etiket, alan, yukseklik):

        return st.text_area(
            etiket,
            value=temizle(form_verisi.get(alan)),
            height=yukseklik,
            key=f"{form_key}_{alan}"
        )

    # Mevcut kategorileri yalnızca kullanıcının kendi kayıtlarından al.
    try:
        turler = {temizle(b.get("yayin_turu")) for b in kitaplari_getir()}
    except Exception:
        st.error("Yayın türleri okunamadı. Lütfen tekrar deneyin.")
        return
    turler.discard("")
    mevcut_tur = temizle(form_verisi.get("yayin_turu"))
    if mevcut_tur:
        turler.add(mevcut_tur)
    turler.add("Kitap")
    tur_listesi = sorted(turler, key=turkce_normalize)
    # None boş değeri temsil eder; gerçek kategori adlarıyla çakışmaz.
    tur_secenekleri = [None] + tur_listesi

    with st.form(form_key):

        baslik = metin_alani(
            "Kitap / yayın başlığı *",
            "baslik"
        )

        yazar = metin_alani(
            "Yazar",
            "yazar"
        )

        isbn = metin_alani(
            "ISBN",
            "isbn"
        )

        secilen_tur = st.selectbox(
            "Yayın türü", tur_secenekleri,
            index=tur_secenekleri.index(mevcut_tur or None),
            format_func=lambda t: t if t is not None else "Belirtilmemiş",
            key=f"{form_key}_yayin_turu_secim"
        )
        yeni_tur = st.text_input(
            "Yeni yayın türü (isteğe bağlı)",
            help="Listede bulunmayan bir tür eklemek için doldurun. Bu alan doluysa seçilen tür yerine kullanılır.",
            key=f"{form_key}_yeni_yayin_turu"
        )

        yayinevi = metin_alani(
            "Yayınevi",
            "yayinevi"
        )

        yayin_yeri = metin_alani(
            "Yayın yeri",
            "yayin_yeri"
        )

        yayin_yili = st.number_input(
            "Yayın yılı (bilinmiyorsa 0)",
            min_value=0,
            max_value=2200,
            value=int(
                form_verisi.get("yayin_yili") or 0
            ),
            step=1,
            key=f"{form_key}_yayin_yili"
        )

        baski = metin_alani(
            "Baskı",
            "baski"
        )

        cilt = metin_alani(
            "Cilt",
            "cilt"
        )

        sayi = metin_alani(
            "Sayı",
            "sayi"
        )

        raf_no = metin_alani(
            "Raf numarası",
            "raf_no"
        )

        durum = st.selectbox(
            "Durum",
            durumlar,
            index=durumlar.index(mevcut_durum),
            key=f"{form_key}_durum"
        )

        with st.expander(
            "Diğer bibliyografik bilgiler"
        ):

            doi = metin_alani(
                "DOI",
                "doi"
            )

            kaynak_yayin = metin_alani(
                "Kaynak yayın",
                "kaynak_yayin"
            )

            sayfa_araligi = metin_alani(
                "Sayfa aralığı",
                "sayfa_araligi"
            )

        icindekiler = uzun_metin(
            "İçindekiler",
            "icindekiler",
            250
        )

        sozcuk_dizini = uzun_metin(
            "Sözcük dizini (Fihrist)",
            "sozcuk_dizini",
            150
        )

        anahtar_kelimeler = metin_alani(
            "Anahtar kelimeler",
            "anahtar_kelimeler"
        )

        notlar = uzun_metin(
            "Kişisel notlar",
            "notlar",
            120
        )

        isbn_onay = st.checkbox(
            "Aynı ISBN ile başka kayıt varsa "
            "yine de kaydet.",
            key=f"{form_key}_isbn_onay"
        )

        submitted = st.form_submit_button(
            "Değişiklikleri kaydet"
            if duzenleme
            else "Kitabı kaydet",
            use_container_width=True
        )

    if not submitted:
        return

    if not baslik.strip():

        st.error(
            "Yayın başlığı boş bırakılamaz."
        )

        return

    yayin_turu = secilen_tur
    if yeni_tur.strip():
        aday = " ".join(yeni_tur.split())
        def tur_anahtari(t):
            return turkce_normalize(" ".join(t.split()))
        eslesen = [t for t in tur_listesi if tur_anahtari(t) == tur_anahtari(aday)]
        if len(eslesen) > 1 and aday not in eslesen:
            st.warning("Bu türün birden fazla yazımı mevcut. Yeni tür alanını temizleyip listeden seçim yapın.")
            return
        yayin_turu = aday if aday in eslesen or not eslesen else eslesen[0]

    isbn = isbn_temizle(isbn)

    # ISBN zorunlu değildir.
    # Eski kayıtlardaki mevcut hatalı ISBN'ler
    # başka alanlar düzenlenirken korunabilir.

    eski_isbn = isbn_temizle(
        kitap.get("isbn")
    )

    isbn_degisti = (
        not duzenleme
        or isbn != eski_isbn
    )

    if isbn and isbn_degisti:

        if not isbn_gecerli_mi(isbn):

            st.error(
                "ISBN numarası geçersiz. "
                "Numarayı kontrol edin veya "
                "ISBN alanını boş bırakın."
            )

            return

        try:

            eslesmeler = isbn_eslesmeleri(
                isbn,
                kitap.get("id")
            )

        except Exception:

            st.error(
                "ISBN eşleşme kontrolü yapılamadı."
            )

            return

        if eslesmeler and not isbn_onay:

            st.error(
                "Bu ISBN ile kitaplığınızda "
                "başka yayın kaydı bulunuyor."
            )

            for eslesen in eslesmeler:
                st.write(
                    kitap_etiketi(eslesen)
                )

            st.info(
                "Farklı bir nüsha kaydediyorsanız "
                "onay kutusunu işaretleyip "
                "tekrar kaydedebilirsiniz."
            )

            return

    veri = {
        "baslik": baslik.strip(),
        "yazar": bos_ise_null(yazar),
        "isbn": bos_ise_null(isbn),
        "yayin_turu": bos_ise_null(yayin_turu),
        "yayinevi": bos_ise_null(yayinevi),
        "yayin_yeri": bos_ise_null(yayin_yeri),
        "yayin_yili": (
            int(yayin_yili)
            if yayin_yili else None
        ),
        "baski": bos_ise_null(baski),
        "cilt": bos_ise_null(cilt),
        "sayi": bos_ise_null(sayi),
        "raf_no": bos_ise_null(raf_no),
        "durum": durum,
        "doi": bos_ise_null(doi),
        "kaynak_yayin": bos_ise_null(kaynak_yayin),
        "sayfa_araligi": bos_ise_null(sayfa_araligi),
        "icindekiler": bos_ise_null(icindekiler),
        "sozcuk_dizini": bos_ise_null(sozcuk_dizini),
        "anahtar_kelimeler": bos_ise_null(anahtar_kelimeler),
        "notlar": bos_ise_null(notlar)
    }

    try:

        if duzenleme:

            # Yalnızca değişen alanları güncelle

            degisen_veri = {
                alan: deger
                for alan, deger in veri.items()
                if temizle(deger) != temizle(
                    kitap.get(alan)
                )
            }

            if not isbn_degisti:
                degisen_veri.pop("isbn", None)

            if not degisen_veri:

                st.info(
                    "Değiştirilen bilgi bulunmuyor."
                )

                return

            degisen_veri["guncellenme_tarihi"] = (
                datetime.now(
                    timezone.utc
                ).isoformat()
            )

            result = (
                sb.table("kitaplar")
                .update(degisen_veri)
                .eq("id", kitap["id"])
                .eq("kullanici_id", user_id)
                .execute()
            )

            if not result.data:

                st.error(
                    "Kayıt güncellenemedi."
                )

                return

            st.session_state.pop(f"edit_oneri_{kitap['id']}", None)
            st.session_state.pop(f"edit_kaynak_{kitap['id']}", None)
            st.session_state.edit_version = st.session_state.get("edit_version", 0) + 1
            st.session_state.edit_mesaji = "Kitap bilgileri güncellendi."
            st.rerun()

        else:

            veri["kullanici_id"] = user_id

            veri["guncellenme_tarihi"] = (
                datetime.now(
                    timezone.utc
                ).isoformat()
            )

            result = (
                sb.table("kitaplar")
                .insert(veri)
                .execute()
            )

            if not result.data:

                st.error(
                    "Kayıt doğrulanamadı."
                )

                return

            st.session_state.pop(
                "isbn_kunye",
                None
            )

            st.session_state.form_version = (
                st.session_state.get(
                    "form_version", 0
                ) + 1
            )

            st.session_state.isbn_sorgu_temizle = True

            st.session_state.kayit_mesaji = (
                "Kitap başarıyla kaydedildi."
            )

            st.rerun()

    except Exception as e:

        st.error(
            "Kayıt işlemi tamamlanamadı."
        )

        st.caption("İşlem başarısız oldu. Bilgileri ve bağlantınızı kontrol edin.")


# ==========================================
# SOL MENÜ
# ==========================================


# APA 7 — otomatik, salt okunur kaynakça taslakları

def apa_yazar(ad):
    ad = temizle(ad)
    if not ad:
        return 'Yazar bilgisi eksik'
    if re.search(r'\b(?:üniversitesi|bakanlığı|kurumu|kuruluşu|derneği|başkanlığı|komisyonu|kurulu|genel müdürlüğü|university|association)\b', ad, re.I) or ad.isupper():
        return ad
    if re.fullmatch(r'[^,]+,\s*(?:[^\W\d_]\.\s*)+', ad):
        return ad
    adlar = re.split(r'\s*(?:;|,|&|\s+ve\s+|\s+and\s+)\s*', ad)
    sonuc = []
    for a in filter(None, adlar):
        kel = a.split()
        sonuc.append(kel[-1] + ', ' + ' '.join(k[0].replace('i','İ').upper()+'.' for k in kel[:-1]) if len(kel)>1 else a)
    if not sonuc: return 'Yazar bilgisi eksik'
    if len(sonuc)>20:
        return ', '.join(sonuc[:19]) + ', … ' + sonuc[-1]
    return ', '.join(sonuc[:-1]) + ', & ' + sonuc[-1] if len(sonuc)>1 else sonuc[0]


def apa_baslik(s):
    # Özel adları bütünüyle küçük harfe dönüştürmek güvenli değildir.
    s = temizle(s)
    if not s: return 'Başlık eksik'
    # Yalnızca sık kullanılan genel sözcüklerde muhafazakâr dönüşüm.
    genel = {'giriş','öğretimi','eğitimi','araştırma','araştırmaları','becerileri','yaklaşımlar','temelleri','yöntemleri','bilgiler','gelişimi','tarihi','üzerine','ile','ve','için','bir','yeni','genel','özel'}
    kel = s.split()
    return ' '.join(k.translate(str.maketrans('İI','iı')).lower() if i and turkce_normalize(k) in genel and not kel[i-1].endswith(':') else k for i,k in enumerate(kel))


def apa_otomatik(b):
    g = lambda k: temizle(b.get(k))
    t = turkce_normalize(g('yayin_turu'))
    bas = apa_baslik(g('baslik')); y = apa_yazar(g('yazar')); yil = g('yayin_yili') or 'Yayın yılı eksik'
    yay = g('yayinevi') or 'Yayınevi eksik'; kaynak = g('kaynak_yayin'); sayfa = g('sayfa_araligi'); cilt = g('cilt'); sayi = g('sayi')
    baski = g('baski'); doi = g('doi'); p=[]; u=[]
    def ek(s,i=False):
        if s: p.append((s,i))
    def nokta(s): return s if s.endswith(('.', '?', '!')) else s+'.'
    def kitap_baslik():
        ek(bas,True)
        ayr=[]
        if baski and not re.fullmatch(r'1\s*\.?\s*(?:bs\.?|baskı)?',baski,re.I):
            ayr.append(baski+' . bs.' if baski.isdigit() else baski)
        if cilt: ayr.append('Cilt '+cilt)
        if ayr: ek(' ('+', '.join(ayr).replace(' . bs.','. bs.')+')')
        ek('. ')
    if not t: u.append('Yayın türü eksik; kitap biçimi varsayıldı.')
    if g('yazar'): u.append('Otomatik yazar ve başlık biçimini, özel adları ve yazar rollerini kontrol edin.')
    derleme = t in ('derleme','editörlü kitap','bölümlü kitap')
    if derleme: u.append('Kitabın tamamı esas alındı; kayıtlı kişinin editör/derleyen rolünü doğrulayın.')
    bildiri = 'bildiri' in t or 'sempozyum' in t or 'kongre' in t
    if bildiri and not kaynak:
        u.append('Bildiri kitabı mı, münferit bildiri mi, sunum mu olduğu belirsiz; bildiri kitabı taslağı gösteriliyor.')
    if derleme or (bildiri and not kaynak and 'sunum' not in t and 'yayımlanmamış' not in t):
        ek(nokta(y)+' (Editör/derleyen rolü doğrulanmalı). ')
    else: ek(nokta(y)+' ')
    ek('('+yil+'). ')
    if 'makale' in t or t in ('dergi yazısı','gazete yazısı','gazete makalesi','popüler dergi yazısı'):
        ek(nokta(bas)+' '); ek(kaynak or 'Dergi/gazete adı eksik',True)
        if t not in ('gazete yazısı','gazete makalesi'):
            ek(', '+(cilt or 'Cilt bilgisi eksik'),True)
            if sayi: ek('('+sayi+')')
        ek(', '+(sayfa or 'Sayfa aralığı/makale numarası eksik')+'. ')
    elif t in ('kitap bölümü','ansiklopedi maddesi') or (bildiri and kaynak and 'sunum' not in t and 'yayımlanmamış' not in t and turkce_normalize(kaynak)!=turkce_normalize(g('baslik'))):
        ek(nokta(bas)+' Editör bilgisi eksik (Ed.), '); ek(kaynak or 'Üst yayın adı eksik',True)
        ek(' (ss. '+(sayfa or 'Sayfa aralığı eksik')+'). '+nokta(yay)+' ')
        if bildiri: u.append('Bildiri kitabında yayımlanmış bölüm biçimi varsayıldı.')
    elif 'sunum' in t or 'yayımlanmamış bildiri' in t:
        ek(bas,True); ek(' [Bildiri sunumu]. '+(kaynak or 'Etkinlik adı eksik')+', '+(g('yayin_yeri') or 'Etkinlik yeri eksik')+'. '); u.append('Etkinliğin gün ve ay bilgisi eksik; yıl alanına ekleyin.')
    elif 'tez' in t:
        ek(bas,True); ek(' [Tez türü ve yayımlanma durumu eksik]. '+(yay if g('yayinevi') else 'Üniversite bilgisi eksik')+'. ')
    elif 'çeviri' in t:
        ek(bas,True); ek(' (Çevirmen bilgisi eksik, Çev.). '+nokta(yay)+' (Özgün yayın yılı eksik). ')
    else:
        kitap_baslik(); ek(nokta(yay)+' ')
        if t and t not in ('kitap','bölümlü kitap','derleme','editörlü kitap','ansiklopedi','roman','çocuk klasikleri','çocuk kitabı','çizgi roman','biyografik roman','atlas','rapor','kurumsal rapor') and not bildiri:
            u.append('Bu yayın türü için kitap biçimi geçici olarak kullanıldı; türü doğrulayın.')
        if t in ('rapor','kurumsal rapor'): u.append('Varsa rapor numarasını ve erişim adresini ekleyin; yazar ve yayınevi aynıysa yayınevini çıkarın.')
    if doi:
        d=re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)','',doi,flags=re.I)
        ek('https://doi.org/'+d if re.fullmatch(r'10\.\d{4,9}/\S+',d) else 'DOI biçimi doğrulanmalı: '+doi)
    return p,u


with st.sidebar:
    st.success("Oturum açık")
    st.caption("15 dakika hareketsizlikte oturum sona erer.")
    st.markdown("**Menü**")
    sayfalar = ["Kitap ara", "Kitap ekle", "Kitap düzenle", "Kitap sil",
                "İstatistikler", "Dışa Aktarma ve Yedekleme", "APA 7 Kaynakça"]
    if st.session_state.get("aktif_sayfa") not in sayfalar:
        st.session_state.aktif_sayfa = sayfalar[0]
    def sayfa_sec(ad):
        st.session_state.aktif_sayfa = ad
        st.session_state.mobil_menu_kapat = st.session_state.get("mobil_menu_secim_no", 0) + 1
        st.session_state.mobil_menu_secim_no = st.session_state.mobil_menu_kapat
    for ad in sayfalar:
        st.button(ad, key="menu_" + ad, use_container_width=True,
                  type="primary" if st.session_state.aktif_sayfa == ad else "secondary",
                  on_click=sayfa_sec, args=(ad,))
    st.divider()
    if st.button("Çıkış yap", use_container_width=True):
        oturumu_kapat()
    st.caption("Akademik Kitaplığım — Sürüm 3.9.4")

page = st.session_state.aktif_sayfa
mobil_secim = st.session_state.pop("mobil_menu_kapat", None)
if mobil_secim is not None:
    # En iyi çaba: Streamlit DOM değişirse manuel kapatma kullanılabilir.
    component_html("<!-- menu-selection: " + str(mobil_secim) + " -->" + """<script>
    try {
      const w = window.parent;
      if (w.matchMedia('(max-width: 768px)').matches) {
        const d = w.document;
        const b = d.querySelector('[data-testid="stSidebarCollapseButton"] button, button[data-testid="stSidebarCollapseButton"], [data-testid="stSidebar"] button[aria-label="Close sidebar"]');
        if (b && b.getClientRects().length) b.click();
      }
    } catch (_) {}
    </script>""", height=0, width=0)

# ==========================================
# KİTAP ARAMA
# ==========================================

if page == "Kitap ara":

    try:
        tum_kitaplar = kitaplari_getir()
    except Exception as e:
        st.error("Kitaplar okunamadı.")
        st.caption("İşlem başarısız oldu. Bilgileri ve bağlantınızı kontrol edin.")
        st.stop()

    st.caption(f"Kitaplığınızdaki toplam yayın: {len(tum_kitaplar)}")
    arama_alanlari = {
        "baslik": "Başlık", "yazar": "Yazar", "isbn": "ISBN",
        "yayinevi": "Yayınevi", "yayin_yeri": "Yayın yeri",
        "yayin_yili": "Yayın yılı", "yayin_turu": "Yayın türü",
        "baski": "Baskı", "cilt": "Cilt", "sayi": "Sayı",
        "doi": "DOI", "kaynak_yayin": "Kaynak yayın",
        "sayfa_araligi": "Sayfa aralığı", "excel_sira_no": "Excel sıra numarası",
        "icindekiler": "İçindekiler", "sozcuk_dizini": "Sözcük dizini (Fihrist)",
        "anahtar_kelimeler": "Anahtar kelimeler", "notlar": "Kişisel notlar"
    }
    kapsamlar = {
        "Tüm alanlar": list(arama_alanlari),
        "Yayın künyesi": list(arama_alanlari)[:-4],
        "İçindekiler": ["icindekiler"],
        "Sözcük dizini (Fihrist)": ["sozcuk_dizini"],
        "Anahtar kelimeler": ["anahtar_kelimeler"],
        "Kişisel notlar": ["notlar"]
    }
    def arama_temizle():
        st.session_state.update({
            "ara_sorgu": "",
            "ara_kapsam": "Tüm alanlar",
            "ara_tur": [],
            "ara_durum": [],
            "ara_raf": [],
            "ara_yil": "Tümü",
            "ara_siralama": "Başlık (A–Z)",
            "ara_sayfa": 1
        })
        for anahtar in ("ara_alt", "ara_ust", "ara_imza"):
            st.session_state.pop(anahtar, None)

    query = st.text_input("Aranacak ifade", placeholder="Örn. Osmanlı eğitim", key="ara_sorgu")
    kapsam = st.selectbox("Arama kapsamı", list(kapsamlar), key="ara_kapsam")
    secili_alanlar = kapsamlar[kapsam]
    kelimeler = turkce_normalize(query).split()
    st.caption("Bütün arama sözcükleri seçilen alanlarda bulunmalıdır; farklı alanlarda eşleşebilir.")

    def secenekler(alan):
        return sorted({temizle(b.get(alan)) for b in tum_kitaplar if temizle(b.get(alan))}, key=turkce_normalize)

    with st.expander("Gelişmiş filtreler ve sıralama"):
        tur = st.multiselect("Yayın türü", secenekler("yayin_turu"), key="ara_tur")
        durum = st.multiselect("Durum", secenekler("durum"), key="ara_durum")
        raf = st.multiselect("Raf numarası", secenekler("raf_no"), key="ara_raf")
        yil_modu = st.selectbox("Yayın yılı", ["Tümü", "Yıl aralığı", "Yılı bilinmeyenler"], key="ara_yil")
        yillar = [b["yayin_yili"] for b in tum_kitaplar if isinstance(b.get("yayin_yili"), int) and b["yayin_yili"] > 0]
        alt, ust = min(yillar, default=1000), max(yillar, default=2200)
        if yil_modu == "Yıl aralığı":
            alt = st.number_input("Başlangıç yılı", min_value=1, max_value=2200, value=min(alt, 2200), step=1, key="ara_alt")
            ust = st.number_input("Bitiş yılı", min_value=1, max_value=2200, value=min(ust, 2200), step=1, key="ara_ust")
        siralama = st.selectbox("Sıralama", ["Başlık (A–Z)", "Yazar (A–Z)", "Yayın yılı (yeniden eskiye)", "Yayın yılı (eskiden yeniye)"], key="ara_siralama")
        st.button("Filtreleri temizle", on_click=arama_temizle)

    kitaplar = kitap_filtrele(tum_kitaplar, query, secili_alanlar)
    for alan, secim in [("yayin_turu", tur), ("durum", durum), ("raf_no", raf)]:
        if secim:
            kitaplar = [b for b in kitaplar if temizle(b.get(alan)) in secim]
    if yil_modu == "Yıl aralığı":
        if alt > ust:
            st.warning("Başlangıç yılı bitiş yılından büyük olamaz.")
            st.stop()
        kitaplar = [b for b in kitaplar if b.get("yayin_yili") and alt <= b["yayin_yili"] <= ust]
    elif yil_modu == "Yılı bilinmeyenler":
        kitaplar = [b for b in kitaplar if not b.get("yayin_yili")]

    def turkce_sira(metin):
        alfabe = "abcçdefgğhıijklmnoöprsştuüvyz"
        return tuple((0, alfabe.index(c)) if c in alfabe else (1, ord(c)) for c in turkce_normalize(metin))

    kitaplar.sort(key=lambda b: (turkce_sira(b.get("baslik")), str(b["id"])))
    if siralama == "Yazar (A–Z)":
        kitaplar.sort(key=lambda b: (not bool(temizle(b.get("yazar"))), turkce_sira(b.get("yazar"))))
    elif siralama.startswith("Yayın yılı"):
        yon = -1 if "yeniden" in siralama else 1
        kitaplar.sort(key=lambda b: (not bool(b.get("yayin_yili")), yon * (b.get("yayin_yili") or 0)))

    st.write(f"**{len(kitaplar)} yayın bulundu.**")
    if not kitaplar:
        st.info("Arama ve filtrelerinize uygun yayın bulunamadı.")
        st.stop()
    with st.expander("Arama sonuçlarını Excel’e aktar"):
        st.caption(f"Tüm eşleşen {len(kitaplar)} yayın aktarılır; yalnızca görünen sayfa değil.")
        if st.checkbox("Excel dosyasını hazırla", key="ara_excel_hazirla"):
            excel_indirme(kitaplar, "ara_excel_indir", "akademik_kitaplik_arama")
    sayfa_boyutu = 20
    sayfa_sayisi = (len(kitaplar) + sayfa_boyutu - 1) // sayfa_boyutu
    imza = (query, kapsam, tuple(tur), tuple(durum), tuple(raf), yil_modu, alt, ust, siralama)
    if st.session_state.get("ara_imza") != imza:
        st.session_state["ara_sayfa"] = 1
        st.session_state["ara_imza"] = imza
    if st.session_state.get("ara_sayfa", 1) > sayfa_sayisi:
        st.session_state["ara_sayfa"] = 1
    sayfa = st.selectbox("Sonuç sayfası", range(1, sayfa_sayisi + 1), key="ara_sayfa")
    baslangic = (sayfa - 1) * sayfa_boyutu

    for b in kitaplar[
        baslangic:baslangic + sayfa_boyutu
    ]:

        with st.expander(
            kitap_etiketi(b)
        ):

            if kelimeler:
                eslesen = [etiket for alan, etiket in arama_alanlari.items()
                           if alan in secili_alanlar and any(
                               k in turkce_normalize(b.get(alan)) for k in kelimeler)]
                st.caption("Eşleşen alanlar: " + ", ".join(eslesen))

            alanlar = {
                "ISBN": "isbn",
                "Yayın türü": "yayin_turu",
                "Yayınevi": "yayinevi",
                "Yayın yeri": "yayin_yeri",
                "Yayın yılı": "yayin_yili",
                "Baskı": "baski",
                "Cilt": "cilt",
                "Sayı": "sayi",
                "Raf": "raf_no",
                "Durum": "durum",
                "DOI": "doi",
                "Kaynak yayın": "kaynak_yayin",
                "Sayfa aralığı": "sayfa_araligi"
            }

            kunye = [
                f"<div><strong>{html.escape(etiket)}:</strong> {html.escape(temizle(b[alan]))}</div>"
                for etiket, alan in alanlar.items() if b.get(alan)
            ]
            if kunye:
                st.markdown('<div class="kitap-kunye">' + ''.join(kunye) + '</div>', unsafe_allow_html=True)

            for etiket, alan in [
                ("İçindekiler", "icindekiler"),
                ("Sözcük dizini (Fihrist)", "sozcuk_dizini"),
                ("Anahtar kelimeler", "anahtar_kelimeler"),
                ("Kişisel notlar", "notlar")
            ]:
                if b.get(alan):
                    st.markdown(
                        f'<div><strong>{html.escape(etiket)}</strong></div>'
                        f'<div class="kitap-metin" tabindex="0" role="region" '
                        f'aria-label="{html.escape(etiket, quote=True)}">'
                        f'{html.escape(temizle(b[alan]))}</div>',
                        unsafe_allow_html=True
                    )


# ==========================================
# KİTAP EKLEME VE ISBN SORGULAMA
# ==========================================

elif page == "Kitap ekle":

    st.subheader("Yeni yayın ekle")

    if "kayit_mesaji" in st.session_state:

        st.toast(st.session_state.pop("kayit_mesaji"), icon="✅")

    st.markdown("### ISBN ile otomatik künye")

    st.caption(
        "ISBN-10 veya ISBN-13 numarasını girerek "
        "Open Library üzerinden künye getirebilirsiniz."
    )

    if st.session_state.pop("isbn_sorgu_temizle", False):
        st.session_state["isbn_sorgu"] = ""

    sorgu_isbn = st.text_input(
        "Sorgulanacak ISBN",
        placeholder="Örn. 9786050918120",
        key="isbn_sorgu"
    )

    if st.button(
        "🔍 Künye getir",
        use_container_width=True
    ):

        temiz_isbn = isbn_temizle(
            sorgu_isbn
        )

        if not isbn_gecerli_mi(
            temiz_isbn
        ):

            st.error(
                "Geçerli bir ISBN-10 veya "
                "ISBN-13 numarası girin."
            )

        else:

            try:

                with st.spinner(
                    "Bibliyografik bilgiler aranıyor..."
                ):

                    sonuc = open_library_isbn_sorgula(
                        temiz_isbn
                    )

                if sonuc:

                    st.session_state.isbn_kunye = sonuc

                    st.session_state.form_version = (
                        st.session_state.get(
                            "form_version", 0
                        ) + 1
                    )

                else:

                    st.warning(
                        "Open Library'de bu ISBN "
                        "ile eşleşen yayın bulunamadı. "
                        "Manuel kayıt yapabilirsiniz."
                    )

            except requests.Timeout:

                st.error(
                    "Open Library yanıt vermedi. "
                    "Daha sonra tekrar deneyin."
                )

            except requests.RequestException:

                st.error(
                    "Open Library bağlantı hatası. "
                    "Manuel kayıt yapabilirsiniz."
                )

            except ValueError as e:

                st.warning(str(e))

    if st.button(
        "Formu temizle / Manuel kayıt"
    ):

        st.session_state.isbn_sorgu_temizle = True

        st.session_state.pop(
            "isbn_kunye",
            None
        )

        st.session_state.form_version = (
            st.session_state.get(
                "form_version", 0
            ) + 1
        )

        st.rerun()

    kunye = st.session_state.get(
        "isbn_kunye"
    )

    if kunye:

        st.success(
            "Open Library künyesi forma aktarıldı."
        )

        st.warning(
            "Yazar, yayınevi, Türkçe karakterler, "
            "baskı ve yayın yılı bilgilerini "
            "elinizdeki kitapla karşılaştırın."
        )

        if isbn_temizle(sorgu_isbn) != kunye["isbn"]:

            st.info(
                "Formda önceki başarılı sorgunun "
                "künyesi bulunuyor."
            )

        if kunye.get("yazar_uyarisi"):

            st.warning(
                "Bazı yazar bilgileri getirilemedi."
            )

        if kunye.get("sayfa_sayisi"):

            st.caption(
                "Kaynakta belirtilen sayfa sayısı: "
                f"{kunye['sayfa_sayisi']}"
            )

        if kunye.get("kaynak_tarih"):

            st.caption(
                "Kaynakta belirtilen yayın tarihi: "
                f"{kunye['kaynak_tarih']}"
            )

        yayinevleri = kunye.get(
            "alternatif_yayinevleri"
        ) or []

        if len(yayinevleri) > 1:

            st.caption(
                "Kaynakta yer alan yayınevi adları: "
                + " / ".join(yayinevleri)
            )

        kaynak_key = kunye.get(
            "kaynak_key"
        )

        if re.fullmatch(
            r"/books/OL\d+M",
            temizle(kaynak_key)
        ):

            st.markdown(
                "[Open Library kaynak kaydını aç]"
                f"({OPEN_LIBRARY}{kaynak_key})"
            )

        try:

            eslesmeler = isbn_eslesmeleri(
                kunye["isbn"]
            )

            if eslesmeler:

                st.error(
                    "Bu ISBN kitaplığınızda "
                    "zaten bulunuyor."
                )

                for eslesen in eslesmeler:

                    st.write(
                        kitap_etiketi(eslesen)
                    )

        except Exception:

            st.warning(
                "Mevcut ISBN kayıtları kontrol edilemedi."
            )

    st.divider()

    st.markdown("### Bibliyografik bilgiler")

    kitap_formu(kunye)


# ==========================================
# KİTAP DÜZENLEME
# ==========================================

elif page == "Kitap düzenle":

    if "edit_mesaji" in st.session_state:
        st.toast(st.session_state.pop("edit_mesaji"), icon="✅")

    st.subheader(
        "Mevcut yayını düzenle"
    )

    query = st.text_input(
        "Düzenlenecek yayını ara",
        placeholder="Kitap adı, yazar veya ISBN"
    )

    if not query.strip():

        st.info(
            "Düzenlemek istediğiniz yayını arayın."
        )

        st.stop()

    try:

        kitaplar = kitaplari_getir()

    except Exception as e:

        st.error("Kitaplar okunamadı.")
        st.caption("İşlem başarısız oldu. Bilgileri ve bağlantınızı kontrol edin.")
        st.stop()

    kitaplar = kitap_filtrele(
        kitaplar,
        query,
        [
            "baslik",
            "yazar",
            "isbn",
            "yayinevi",
            "excel_sira_no"
        ]
    )

    if not kitaplar:

        st.warning(
            "Aramanıza uygun yayın bulunamadı."
        )

        st.stop()

    st.write(
        f"**{len(kitaplar)} yayın bulundu.**"
    )

    kitap_sozlugu = {
        b["id"]: b
        for b in kitaplar
    }

    secilen_id = st.selectbox(
        "Düzenlenecek yayını seçin",
        options=list(
            kitap_sozlugu.keys()
        ),
        format_func=lambda x: kitap_etiketi(
            kitap_sozlugu[x]
        )
    )

    kitap = kitap_sozlugu[secilen_id]
    st.markdown("### ISBN ile mevcut künyeyi tamamla")
    st.caption("Kaynak bilgileri önce karşılaştırılır. Veritabanı yalnızca düzenleme formu kaydedildiğinde değişir.")
    isbn_adayi = st.text_input(
        "Künye tamamlamak için ISBN",
        value=temizle(kitap.get("isbn")),
        key=f"edit_isbn_lookup_{secilen_id}"
    )
    kaynak_anahtar = f"edit_kaynak_{secilen_id}"
    oneri_anahtar = f"edit_oneri_{secilen_id}"
    if st.button("ISBN ile künye getir", key=f"lookup_{secilen_id}"):
        st.session_state.pop(kaynak_anahtar, None)
        try:
            with st.spinner("Bibliyografik bilgiler aranıyor..."):
                sonuc = open_library_isbn_sorgula(isbn_adayi)
            if sonuc:
                st.session_state[kaynak_anahtar] = sonuc
            else:
                st.warning("Open Library'de eşleşen yayın bulunamadı.")
        except (requests.RequestException, ValueError) as e:
            st.warning(f"Künye getirilemedi: {e}")
    kaynak = st.session_state.get(kaynak_anahtar)
    if kaynak and isbn_temizle(isbn_adayi) == kaynak.get("isbn"):
        st.warning("Kaynak kaydının elinizdeki baskıya ait olduğunu kontrol edin. Dolu alanlar varsayılan olarak korunur.")
        if kaynak.get("yazar_uyarisi"):
            st.warning("Bazı yazar bilgileri getirilemedi.")
        if kaynak.get("kaynak_tarih"):
            st.caption(f"Kaynak yayın tarihi: {kaynak['kaynak_tarih']}")
        if re.fullmatch(r"/books/OL\d+M", temizle(kaynak.get("kaynak_key"))):
            st.markdown(f"[Open Library kaynak kaydını aç]({OPEN_LIBRARY}{kaynak['kaynak_key']})")
        secimler = {}
        with st.form(f"kunye_karsilastir_{secilen_id}_{kaynak['isbn']}"):
            for alan, etiket in {
                "baslik": "Başlık", "yazar": "Yazar", "isbn": "ISBN",
                "yayinevi": "Yayınevi", "yayin_yeri": "Yayın yeri",
                "yayin_yili": "Yayın yılı", "baski": "Baskı"
            }.items():
                mevcut = kitap.get(alan)
                yeni = kaynak.get(alan)
                if not temizle(yeni) or temizle(mevcut) == temizle(yeni):
                    continue
                st.write(f"**{etiket}** — Mevcut: {temizle(mevcut) or 'Boş'} | Kaynak: {temizle(yeni)}")
                if st.checkbox(f"{etiket} bilgisini aktar", value=not bool(temizle(mevcut)), key=f"aktar_{secilen_id}_{kaynak['isbn']}_{alan}"):
                    secimler[alan] = yeni
            aktar = st.form_submit_button("Seçilen bilgileri düzenleme formuna aktar")
        if aktar:
            st.session_state[oneri_anahtar] = secimler
            st.session_state.edit_version = st.session_state.get("edit_version", 0) + 1
            st.rerun()
    oneriler = st.session_state.get(oneri_anahtar, {})
    if oneriler:
        st.info("Seçilen bilgiler forma aktarıldı. Kalıcı kayıt için değişiklikleri kaydedin.")
        if st.button("Aktarılan bilgileri geri al", key=f"geri_{secilen_id}"):
            st.session_state.pop(oneri_anahtar, None)
            st.session_state.edit_version = st.session_state.get("edit_version", 0) + 1
            st.rerun()
    kitap_formu(kitap, oneriler)


# ==========================================
# KİTAP SİLME
# ==========================================

elif page == "Kitap sil":
    st.subheader("Mevcut yayını sil")

    mesaj = st.session_state.pop("silme_mesaji", None)
    if mesaj:
        st.toast(mesaj, icon="✅")

    st.warning(
        "Silme işlemi kalıcıdır. Okunup koleksiyondan çıkarılan "
        "yayınlar için silmek yerine 'Tarandı ve ihraç edildi' "
        "durumunu kullanabilirsiniz."
    )
    query = st.text_input(
        "Silinecek yayını ara",
        placeholder="Kitap adı, yazar, ISBN veya Excel sıra numarası",
        key="silme_sorgu"
    )
    if not query.strip():
        st.info("Silmek istediğiniz yayını arayın.")
        st.stop()

    try:
        kitaplar = kitap_filtrele(
            kitaplari_getir(), query,
            ["baslik", "yazar", "isbn", "yayinevi", "excel_sira_no"]
        )
    except Exception:
        st.error("Yayınlar okunamadı. Silme işlemi yapılmadı.")
        st.stop()

    if not kitaplar:
        st.info("Aramanıza uygun yayın bulunamadı.")
        st.stop()

    st.write(f"**{len(kitaplar)} yayın bulundu.**")
    kitap_sozlugu = {b["id"]: b for b in kitaplar}
    secilen_id = st.selectbox(
        "Silinecek yayını seçin",
        options=list(kitap_sozlugu),
        index=None,
        placeholder="Bir yayın seçin",
        format_func=lambda x: kitap_etiketi(kitap_sozlugu[x]),
        key="silme_secim"
    )
    if secilen_id is None:
        st.stop()

    kitap = kitap_sozlugu[secilen_id]
    st.markdown("### Silinecek kayıt")
    for etiket, alan in {
        "Başlık": "baslik", "Yazar": "yazar", "ISBN": "isbn",
        "Yayın türü": "yayin_turu", "Yayınevi": "yayinevi",
        "Yayın yeri": "yayin_yeri", "Yayın yılı": "yayin_yili",
        "Baskı": "baski", "Cilt": "cilt", "Sayı": "sayi",
        "Raf": "raf_no", "Durum": "durum", "DOI": "doi",
        "Kaynak yayın": "kaynak_yayin", "Sayfa aralığı": "sayfa_araligi",
        "Excel sıra numarası": "excel_sira_no", "Kayıt kimliği": "id"
    }.items():
        st.write(f"**{etiket}:** {temizle(kitap.get(alan)) or '—'}")

    with st.expander("İçindekiler ve diğer metinler"):
        for etiket, alan in [
            ("İçindekiler", "icindekiler"), ("Sözcük dizini (Fihrist)", "sozcuk_dizini"),
            ("Anahtar kelimeler", "anahtar_kelimeler"), ("Kişisel notlar", "notlar")
        ]:
            st.write(f"**{etiket}:**")
            st.text(temizle(kitap.get(alan)) or "—")

    st.error("Bu kayıt ve içerdiği tüm bilgiler kalıcı olarak silinecektir.")
    # Onaylar seçilen kayıt ve kayıt sürümüne bağlıdır.
    onay_key = f"{secilen_id}_{kitap.get('guncellenme_tarihi')}"
    with st.form(f"silme_form_{onay_key}", clear_on_submit=True):
        onay = st.checkbox("Doğru kaydı seçtiğimi ve işlemin kalıcı olduğunu onaylıyorum.")
        son_onay = st.text_input("Son onay için SİL yazın")
        sil = st.form_submit_button("Yayını kalıcı olarak sil", type="primary")

    if sil:
        if not onay or son_onay.strip() != "SİL":
            st.warning("Her iki onayı da tamamlayın. Kayıt silinmedi.")
            st.stop()
        try:
            sorgu = (
                sb.table("kitaplar").delete()
                .eq("id", secilen_id)
                .eq("kullanici_id", user_id)
            )
            if kitap.get("guncellenme_tarihi") is not None:
                sorgu = sorgu.eq("guncellenme_tarihi", kitap["guncellenme_tarihi"])
            else:
                sorgu = sorgu.is_("guncellenme_tarihi", "null")
            sonuc = sorgu.execute()
            if len(sonuc.data or []) != 1 or sonuc.data[0].get("id") != secilen_id:
                st.warning("Silme sonucu doğrulanamadı. Yeniden arayarak kaydı kontrol edin.")
                st.stop()
            kalan = (
                sb.table("kitaplar").select("id")
                .eq("id", secilen_id).eq("kullanici_id", user_id).execute()
            )
            if kalan.data:
                st.error("Kayıt hâlâ mevcut. Silme doğrulanamadı.")
                st.stop()
        except Exception:
            st.error("Silme işleminin sonucu doğrulanamadı. Tekrar denemeden önce kaydı arayın.")
            st.stop()
        st.session_state.silme_mesaji = f"{kitap['baslik']} başarıyla silindi."
        st.rerun()

# ==========================================
# KİTAPLIK İSTATİSTİKLERİ (3.6.1)
# ==========================================

elif page == "İstatistikler":
    from collections import Counter
    import pandas as pd

    st.subheader("📊 Kitaplık istatistikleri")
    try:
        kayitlar = kitaplari_getir()
    except Exception:
        st.error("İstatistikler için yayınlar okunamadı.")
        st.stop()

    toplam = len(kayitlar)
    if not toplam:
        st.info("Henüz kayıtlı yayın bulunmuyor.")
        st.stop()

    def yuzde(n):
        return 100 * n / toplam

    def dagilim(alan):
        return Counter(temizle(b.get(alan)) or "Belirtilmemiş" for b in kayitlar)

    def grafik(tablo, etiket, sinir=None):
        satirlar = tablo.most_common(sinir)
        if not satirlar:
            st.info("Gösterilecek veri bulunmuyor.")
            return
        df = pd.DataFrame(satirlar, columns=[etiket, "Yayın sayısı"])
        st.bar_chart(df.set_index(etiket))
        st.dataframe(df, hide_index=True, use_container_width=True)

    durumlar = dagilim("durum")
    bekleyen = durumlar["Kaydedildi"] + durumlar["Belirtilmemiş"]
    taranan = durumlar["Tarandı"]
    ihrac = durumlar["Tarandı ve ihraç edildi"] + durumlar["Tarandı ve İndeksten Çıkarıldı"]
    okunan = taranan + ihrac
    diger = toplam - bekleyen - okunan
    mevcut = toplam - ihrac
    a, b = st.columns(2)
    a.metric("Toplam yayın kaydı", toplam)
    b.metric("Okunan / taranan yayın", okunan)
    a.metric("Henüz okunmamış", bekleyen)
    b.metric("Tarandı ve ihraç edildi", ihrac)
    a.metric("İhraç edildi olarak işaretlenmemiş" if diger else "Mevcut fiziksel koleksiyon", mevcut)
    b.metric("Okunmuş ve koleksiyonda", taranan)
    a.metric("Genel okuma oranı", f"%{yuzde(okunan):.1f}")
    b.metric("Mevcut koleksiyonda okuma oranı", f"%{100 * taranan / mevcut:.1f}" if mevcut and not diger else "—")
    st.progress(okunan / toplam)
    st.caption("Genel okuma oranı: okunan tüm kayıtlar / tüm yayın kayıtları. Mevcut koleksiyon oranı: koleksiyondaki okunan kayıtlar / koleksiyondaki tüm kayıtlar. Boş durumlar okunmamış sayılır; eski ve yeni ihraç ifadeleri birlikte değerlendirilir.")
    if diger:
        st.warning(f"{diger} kaydın durumu standart dışı; okunan ya da okunmamış olarak sınıflandırılmadı.")

    t1, t2, t3 = st.tabs(["Koleksiyon", "Bibliyografik dağılım", "Veri doluluğu"])
    with t1:
        st.markdown("### Durum dağılımı")
        grafik(Counter({"Okunmamış": bekleyen, "Okunmuş ve koleksiyonda": taranan, "Okunmuş ve koleksiyondan çıkarılmış": ihrac, **({"Sınıflandırılmamış": diger} if diger else {})}), "Durum")
        with st.expander("Orijinal durum kayıtları"):
            grafik(durumlar, "Orijinal durum")
        st.markdown("### Raf ve fiziksel konum")
        raflar = dagilim("raf_no")
        bos_raf = sum(not temizle(b.get("raf_no")) for b in kayitlar)
        st.metric("Konumu belirtilmiş kayıt", toplam - bos_raf)
        st.caption(f"Konumu belirtilmemiş: {bos_raf} (%{yuzde(bos_raf):.1f}). İhraç edilen kayıtlar da dahildir; boş raf bilgisi her zaman eksik veri anlamına gelmez.")
        grafik(raflar, "Raf / konum")
    with t2:
        st.markdown("### Yayın türleri")
        grafik(dagilim("yayin_turu"), "Yayın türü")
        st.markdown("### Yayın yılları")
        yillar = Counter(b["yayin_yili"] for b in kayitlar if isinstance(b.get("yayin_yili"), int) and b["yayin_yili"] > 0)
        st.caption(f"Yılı bilinmeyen veya geçersiz: {toplam - sum(yillar.values())} kayıt.")
        if yillar:
            df = pd.DataFrame(sorted(yillar.items()), columns=["Yıl", "Yayın sayısı"])
            st.bar_chart(df.assign(Yıl=df["Yıl"].astype(str)).set_index("Yıl"))
            donemler = Counter()
            for yil, adet in yillar.items():
                bas = yil // 10 * 10
                donemler[f"{bas}–{bas+9}"] += adet
            st.markdown("### On yıllık dönemler")
            df = pd.DataFrame(sorted(donemler.items()), columns=["Dönem", "Yayın sayısı"])
            st.bar_chart(df.set_index("Dönem"))
            st.dataframe(df, hide_index=True, use_container_width=True)
        else:
            st.info("Yayın yılı bilgisi bulunmuyor.")
        for alan, etiket in [("yazar", "Yazar"), ("yayinevi", "Yayınevi")]:
            st.markdown(f"### En sık kayıtlı {etiket.lower()} adları (ilk 10)")
            sayilar = Counter(temizle(b.get(alan)) for b in kayitlar if temizle(b.get(alan)))
            grafik(sayilar, etiket, 10)
        st.caption("Yazar ve yayınevi adları kayıtlı metin biçimine göre sayılır; ortak yazarlıklar ayrıştırılmaz, farklı yazımlar birleştirilmez.")
    with t3:
        st.markdown("### Bibliyografik ve içerik alanlarının doluluğu")
        satirlar = []
        for alan, etiket in [("isbn", "ISBN"), ("yazar", "Yazar"), ("yayinevi", "Yayınevi"), ("yayin_yili", "Yayın yılı"), ("raf_no", "Raf numarası"), ("icindekiler", "İçindekiler"), ("sozcuk_dizini", "Sözcük dizini (Fihrist)"), ("anahtar_kelimeler", "Anahtar kelimeler"), ("notlar", "Kişisel notlar")]:
            n = sum(bool(temizle(b.get(alan))) and (alan != "yayin_yili" or bool(b.get(alan))) for b in kayitlar)
            satirlar.append((etiket, n, toplam-n, round(yuzde(n), 1)))
        df = pd.DataFrame(satirlar, columns=["Alan", "Dolu", "Boş", "Doluluk (%)"])
        st.bar_chart(df.set_index("Alan")[["Doluluk (%)"]])
        st.dataframe(df, hide_index=True, use_container_width=True)
        st.caption("Payda tüm yayın kayıtlarıdır. Doluluk, bilginin doğruluğunu veya ilgili yayın türü için zorunlu olduğunu göstermez.")


elif page == "Dışa Aktarma ve Yedekleme":
    st.subheader("Dışa Aktarma ve Yedekleme")
    try:
        kayitlar = kitaplari_getir()
    except Exception:
        st.error("Yayınlar okunamadı; yedek oluşturulmadı.")
        st.stop()
    st.metric("Yedeklenecek yayın kaydı", len(kayitlar))
    st.caption("İhraç edilmiş yayınlar dahil tüm kayıtlar. Veritabanı değiştirilmez.")
    st.warning("Dosyalar kişisel notlar ve kayıt kimlikleri içerebilir. Güvenli bir yerde saklayın.")
    if not kayitlar:
        st.info("Dışa aktarılacak yayın yok.")
        st.stop()
    st.markdown("### Son tam yedekleme işlemi")
    if st.session_state.get("yedek_kayit_hatasi"):
        st.warning("İndirme isteği alındı ancak yedekleme geçmişi kaydedilemedi.")
    try:
        gecmis = (sb.table("yedekleme_gecmisi").select("*")
                  .eq("kullanici_id", user_id).order("yedekleme_tarihi", desc=True)
                  .limit(10).execute().data or [])
        if gecmis:
            son = gecmis[0]
            tarih = datetime.fromisoformat(son["yedekleme_tarihi"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=3)))
            st.metric("Son indirme isteği (Türkiye saati)", tarih.strftime("%d.%m.%Y %H:%M:%S"))
            st.write(f'{son["dosya_turu"]} · {son["yayin_sayisi"]} yayın · {son["dosya_adi"]}')
            with st.expander("Son 10 yedekleme işlemi"):
                st.dataframe([{"Tarih (Türkiye)": datetime.fromisoformat(g["yedekleme_tarihi"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=3))).strftime("%d.%m.%Y %H:%M:%S"), "Biçim": g["dosya_turu"], "Yayın": g["yayin_sayisi"], "Dosya": g["dosya_adi"]} for g in gecmis], hide_index=True)
        else:
            st.warning("Henüz kayıtlı yedekleme işlemi yok.")
    except Exception:
        st.warning("Yedekleme geçmişi okunamadı. Dosya indirme işlemleri kullanılabilir.")
    st.caption("Geçmiş, tam koleksiyon için indirme isteğini kaydeder; cihazınıza kaydın tamamlandığını doğrulamaz.")
    zaman = yedek_zamani()
    ad = "akademik_kitaplik_" + zaman.strftime("%Y-%m-%d_%H-%M-%S") + "_TR"
    st.markdown("### JSON — kayıt yedeği")
    st.download_button("JSON yedeğini indir", json_yedek(kayitlar, zaman), ad + ".json", "application/json", key="tam_json", on_click=yedek_kaydi, args=("JSON", ad + ".json", len(kayitlar)))
    st.caption("Orijinal alanlar, boş değerler ve kayıt kimlikleri korunur. Veritabanı şeması, kullanıcı hesapları ve güvenlik politikaları dahil değildir; otomatik geri yükleme bu sürümde yoktur.")
    st.markdown("### Excel — çalışma dosyası")
    if st.checkbox("Excel dosyasını hazırla", key="tam_excel_hazirla"):
        excel_indirme(kayitlar, "tam_excel", ad, zaman, tam_yedek=True)
    st.markdown("### CSV — veri aktarımı")
    st.download_button("CSV dosyasını indir", csv_aktar(kayitlar), ad + ".csv", "text/csv", key="tam_csv", on_click=yedek_kaydi, args=("CSV", ad + ".csv", len(kayitlar)))
    st.caption("UTF-8 BOM, noktalı virgül ayırıcı. Formül güvenliği için bazı metinlerin başına apostrof eklenir. ISBN sütununu metin olarak içe aktarın. Kayıpsız arşiv için JSON kullanın.")

elif page == 'APA 7 Kaynakça':
    st.subheader('APA 7 Kaynakça')
    st.caption('Ara, kopyala, yapıştır. Eksik bilgiler taslakta gösterilir. Veritabanı değiştirilmez.')
    q = st.text_input('Yayın ara', key='apa_otomatik_ara')
    if not q.strip():
        st.info('Başlık, yazar, ISBN veya içerik ile arama yapın.')
    else:
        try:
            kayitlar = kitaplari_getir()
        except Exception:
            st.error('Yayınlar okunamadı.'); st.stop()
        bulunan = kitap_filtrele(kayitlar, q, ['baslik','yazar','isbn','excel_sira_no','icindekiler','anahtar_kelimeler','sozcuk_dizini','yayinevi'])
        st.write(f'{len(bulunan)} yayın bulundu.')
        if bulunan:
            sayfa_no = st.selectbox('Sonuç sayfası', range(1,(len(bulunan)-1)//20+2), key='apa_sayfa_'+q)
            for b in bulunan[(sayfa_no-1)*20:sayfa_no*20]:
                parcalar, uyarilar = apa_otomatik(b)
                with st.container(border=True):
                    st.caption((temizle(b.get('yayin_turu')) or 'Yayın türü belirtilmemiş')+' · Excel: '+temizle(b.get('excel_sira_no')))
                    st.markdown(''.join('<i>'+html.escape(t)+'</i>' if i else html.escape(t) for t,i in parcalar), unsafe_allow_html=True)
                    st.code(''.join(t for t,i in parcalar).strip(), language=None)
                    if uyarilar: st.warning("\n\n".join(uyarilar))
            st.caption('Kod kutusundaki kopyalama düz metindir. İtalikleri korumak için üstteki biçimlendirilmiş metni seçerek kopyalayın.')
