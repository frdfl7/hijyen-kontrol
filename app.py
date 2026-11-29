import streamlit as st
import fitz
from rapidocr_onnxruntime import RapidOCR
import io
import re
import pandas as pd

st.set_page_config(page_title="Hijyen Belgesi Kontrol Sistemi", layout="wide")

if "giris_yapildi" not in st.session_state:
    st.session_state.giris_yapildi = False

if not st.session_state.giris_yapildi:
    st.title("Hijyen Belgesi Kontrol Paneli")
    sifre = st.text_input("Giriş Şifresi", type="password")
    if st.button("Giriş Yap"):
        if sifre == "1234":
            st.session_state.giris_yapildi = True
            st.rerun()
        else:
            st.error("Hatalı şifre.")
    st.stop()

st.title("Hijyen Belgesi Toplu Tarama & PDF Kontrolü")

@st.cache_resource
def load_ocr():
    return RapidOCR()

ocr_engine = load_ocr()

uploaded_files = st.file_uploader(
    "Taranmış belgeleri (PDF, JPG, PNG) doğrudan buraya sürükleyin",
    type=["pdf", "png", "jpg", "jpeg"],
    accept_multiple_files=True
)

def normalize_tr(text):
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return text.translate(tr_map).upper()

def read_document_text(file_bytes, filename):
    ext = filename.lower().split(".")[-1]
    full_text = ""
    if ext == "pdf":
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        first_img = doc[0].get_pixmap(dpi=150).tobytes("png")
        for page in doc:
            txt = page.get_text("text").strip()
            if len(txt) > 30:
                full_text += txt + "\n"
            else:
                pix = page.get_pixmap(dpi=200)
                res, _ = ocr_engine(pix.tobytes("png"))
                if res:
                    full_text += " ".join([item[1] for item in res]) + "\n"
    else:
        first_img = file_bytes
        res, _ = ocr_engine(file_bytes)
        if res:
            full_text += " ".join([item[1] for item in res]) + "\n"
    return full_text, first_img

def analyze_doc(file_bytes, filename):
    raw_text, preview_img = read_document_text(file_bytes, filename)
    norm_text = normalize_tr(raw_text)
    compact_digits = re.sub(r"\s+", "", raw_text)

    base_name = re.sub(r"\.(pdf|png|jpg|jpeg)$", "", filename, flags=re.IGNORECASE)
    clean_name = normalize_tr(re.sub(r"[_\-\d]+", " ", base_name))
    name_parts = [p for p in clean_name.split() if len(p) >= 2]

    if name_parts and all(part in norm_text for part in name_parts):
        isim_sonuc = "DOĞRU (İsim Eşleşti)"
    else:
        isim_sonuc = "DİKKAT (İsim Eşleşmedi)"

    if "HALK EGITIM" in norm_text:
        kurum_sonuc = "DOĞRU (Halk Eğitimi Merkezi)"
    else:
        kurum_sonuc = "DİKKAT (HEM İbaresi Yok)"

    tckn_list = re.findall(r"[1-9][0-9]{10}", compact_digits)
    tckn = tckn_list[0] if tckn_list else "Okunamadı"

    tokens = re.findall(r"\b[A-Z0-9]{10,25}\b", norm_text)
    barcode = next((t for t in tokens if len(re.findall(r"[A-Z]", t)) >= 2 and len(re.findall(r"[0-9]", t)) >= 3), "Okunamadı")

    return {
        "Dosya Adı": filename,
        "İsim Soyisim Kontrolü": isim_sonuc,
        "Kurum (HEM) Kontrolü": kurum_sonuc,
        "T.C. Kimlik No": tckn,
        "Barkod No": barcode,
        "preview_img": preview_img
    }

if uploaded_files:
    records = []
    bar = st.progress(0)
    for i, f in enumerate(uploaded_files):
        records.append(analyze_doc(f.read(), f.name))
        bar.progress((i + 1) / len(uploaded_files))

    df = pd.DataFrame([{k: v for k, v in r.items() if k != "preview_img"} for r in records])
    st.dataframe(df, use_container_width=True)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Hijyen_Kontrol")

    st.download_button(
        label="Sonuçları Excel Olarak İndir",
        data=output.getvalue(),
        file_name="Hijyen_Kontrol_Sonucu.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    st.divider()
    st.subheader("e-Devlet Mobil Uygulamasından Karekod Okutma")
    for r in records:
        c1, c2 = st.columns([1, 2])
        with c1:
            st.image(r["preview_img"], caption=r["Dosya Adı"], width=230)
        with c2:
            st.markdown(f"### {r['Dosya Adı']}")
            st.write(f"**İsim Kontrolü:** {r['İsim Soyisim Kontrolü']}")
            st.write(f"**Kurum Kontrolü:** {r['Kurum (HEM) Kontrolü']}")
            st.write(f"**T.C. Kimlik No:** {r['T.C. Kimlik No']}")
            st.write(f"**Barkod No:** `{r['Barkod No']}`")
        st.divider()
