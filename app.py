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

st.title("Hijyen Belgesi Toplu Tarama & e-Devlet Takip Paneli")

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

def is_valid_tckn(tckn_str):
    if not re.fullmatch(r"[1-9][0-9]{10}", tckn_str):
        return False
    d = [int(c) for c in tckn_str]
    odd_sum = d[0] + d[2] + d[4] + d[6] + d[8]
    even_sum = d[1] + d[3] + d[5] + d[7]
    d10 = ((odd_sum * 7) - even_sum) % 10
    if d10 != d[9]:
        return False
    d11 = sum(d[:10]) % 10
    return d11 == d[10]

def extract_tckn(raw_text, norm_text):
    # Önce T.C. / Kimlik / TCKN ifadelerine yakın 11 haneli sayıları ara
    context_matches = re.findall(
        r"(?:T\.?\s*C\.?|TCKN|KIMLIK\s*NO|KIMLIK)[^\d]{0,25}([1-9][0-9]{10})",
        norm_text
    )
    for cand in context_matches:
        if is_valid_tckn(cand):
            return cand

    # Metindeki tüm 11 haneli adayları tara (boşluklu yazılmışsa birleştirerek)
    compact_digits = re.sub(r"\s+", "", raw_text)
    candidates = re.findall(r"[1-9][0-9]{10}", compact_digits)
    for cand in candidates:
        if is_valid_tckn(cand):
            return cand

    if context_matches:
        return context_matches[0]
    if candidates:
        return candidates[0]
    return "Okunamadı"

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
    compact_text = re.sub(r"\s+", "", norm_text)

    base_name = re.sub(r"\.(pdf|png|jpg|jpeg)$", "", filename, flags=re.IGNORECASE)
    clean_name = normalize_tr(re.sub(r"[_\-\d]+", " ", base_name))
    name_parts = [p for p in clean_name.split() if len(p) >= 2]

    if name_parts and all(part in norm_text for part in name_parts):
        isim_sonuc = "Eşleşti"
    else:
        isim_sonuc = "Farklı / Kontrol Et"

    hem_keywords = ["HALKEGITIM", "EGITIMMERKEZ", "HAYATBOYU", "MILLIEGITIM"]
    if any(k in compact_text for k in hem_keywords):
        kurum_sonuc = "HEM / MEB Onaylı"
    else:
        kurum_sonuc = "İbare Bulunamadı"

    tckn = extract_tckn(raw_text, norm_text)

    tokens = re.findall(r"\b[A-Z0-9]{10,25}\b", norm_text)
    barcode = next((t for t in tokens if len(re.findall(r"[A-Z]", t)) >= 2 and len(re.findall(r"[0-9]", t)) >= 3), "Okunamadı")

    default_status = "Bekliyor" if (tckn != "Okunamadı" and barcode != "Okunamadı") else "Okunamadı"

    return {
        "e-Devlet Durumu": default_status,
        "Dosya Adı": filename,
        "T.C. Kimlik No": tckn,
        "Barkod No": barcode,
        "İsim Eşleşmesi": isim_sonuc,
        "Kurum Tespiti": kurum_sonuc,
        "Not": "",
        "preview_img": preview_img
    }

if uploaded_files:
    file_sig = tuple((f.name, f.size) for f in uploaded_files)
    if st.session_state.get("last_sig") != file_sig:
        records = []
        bar = st.progress(0)
        for i, f in enumerate(uploaded_files):
            records.append(analyze_doc(f.read(), f.name))
            bar.progress((i + 1) / len(uploaded_files))
        st.session_state.records = records
        st.session_state.last_sig = file_sig

    records = st.session_state.records
    df = pd.DataFrame([{k: v for k, v in r.items() if k != "preview_img"} for r in records])

    st.info("Tablodaki 'e-Devlet Durumu' hücresine tıklayarak Geçerli / Şüpheli seçebilir, sağ üstteki kopyala simgesiyle Barkod ve T.C. numaralarını tek tıkla kopyalayabilirsiniz.")

    edited_df = st.data_editor(
        df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "e-Devlet Durumu": st.column_config.SelectboxColumn(
                "e-Devlet Durumu",
                options=["Bekliyor", "Geçerli", "Şüpheli / Sahte", "Okunamadı"],
                required=True,
            ),
            "Not": st.column_config.TextColumn("Not", width="medium"),
        },
        disabled=["Dosya Adı", "T.C. Kimlik No", "Barkod No", "İsim Eşleşmesi", "Kurum Tespiti"],
    )

    c_stat1, c_stat2, c_stat3, c_stat4 = st.columns(4)
    c_stat1.metric("Toplam Belge", len(edited_df))
    c_stat2.metric("Geçerli", int((edited_df["e-Devlet Durumu"] == "Geçerli").sum()))
    c_stat3.metric("Bekliyor", int((edited_df["e-Devlet Durumu"] == "Bekliyor").sum()))
    c_stat4.metric("Şüpheli / Okunamadı", int(edited_df["e-Devlet Durumu"].isin(["Şüpheli / Sahte", "Okunamadı"]).sum()))

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        edited_df.to_excel(writer, index=False, sheet_name="Hijyen_Kontrol")

    st.download_button(
        label="İşaretlenmiş Sonuçları Excel Olarak İndir",
        data=output.getvalue(),
        file_name="Hijyen_Kontrol_Sonucu.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    st.divider()
    st.subheader("Hızlı Kopyalama & Karekod Önizleme")
    for idx, r in enumerate(records):
        durum = edited_df.iloc[idx]["e-Devlet Durumu"]
        c1, c2 = st.columns([1, 2])
        with c1:
            st.image(r["preview_img"], caption=r["Dosya Adı"], width=230)
        with c2:
            st.markdown(f"### {r['Dosya Adı']} — `{durum}`")
            st.write("**T.C. Kimlik No (Kopyalamak için sağ üstteki simgeye basın):**")
            st.code(r["T.C. Kimlik No"], language=None)
            st.write("**Barkod No (Kopyalamak için sağ üstteki simgeye basın):**")
            st.code(r["Barkod No"], language=None)
            st.write(f"**İsim:** {r['İsim Eşleşmesi']} | **Kurum:** {r['Kurum Tespiti']}")
        st.divider()
