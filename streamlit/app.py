import os
import pandas as pd
import streamlit as st
import plotly.express as px
from sqlalchemy import create_engine
from pathlib import Path

st.set_page_config(
    page_title="Sambal Joelid Analytics",
    page_icon="🌶️",
    layout="wide"
)

# ================= CONFIG =================
st.title("Business Analytics")
st.caption("Sambal Joelid | Dashboard Analisis Operasional")

BRANCHES = [
    "CERVINO",
    "KANTIN GRAHA MANDIRI",
    "RUSUN",
    "PSPT",
    "MASJID"
]

# ================= LOAD CSV =================
BASE_DIR = Path(__file__).resolve().parent

@st.cache_data(ttl=120)
def load_csv():
    csv_path = BASE_DIR / "data" / "master_cervino_long.csv"
    df = pd.read_csv(csv_path)

    df = df[df["is_synthetic"] == 0].copy()
    df["tanggal"] = pd.to_datetime(df["date"])
    df["cabang"] = "CERVINO"

    df["pemakaian"] = pd.to_numeric(df["pemakaian"], errors="coerce")
    df["omzet"] = pd.to_numeric(df["omzet_est"], errors="coerce")
    df["laba"] = pd.to_numeric(df["laba_est"], errors="coerce")

    df["item"] = df["item"].astype(str).str.upper()
    return df

# ================= OPTIONAL NEON =================
@st.cache_data(ttl=120)
def load_neon(url):
    engine = create_engine(url)

    query = """
        SELECT
            r.operational_date AS tanggal,
            b.branch_name AS cabang,
            m.menu_name AS item,
            i.stock_opening + COALESCE(i.addition_1, 0)
                + COALESCE(i.addition_2, 0)
                + COALESCE(i.addition_3, 0)
                - i.stock_closing AS pemakaian,
            i.total_revenue AS omzet,
            i.gross_profit AS laba
        FROM daily_stock_items i
        JOIN daily_stock_reports r ON r.id = i.report_id
        JOIN branches b ON b.id = r.branch_id
        JOIN menus m ON m.id = i.menu_id
        WHERE r.status IN ('submitted', 'verified')
    """

    df = pd.read_sql(query, engine)
    df["tanggal"] = pd.to_datetime(df["tanggal"])
    df["item"] = df["item"].astype(str).str.upper()
    df["cabang"] = df["cabang"].str.upper()
    df["sumber"] = "Neon"

    return df

# ================= COMBINE DATA =================
try:
    data = load_csv()
    data["sumber"] = "CSV"

    neon_url = st.secrets.get("NEON_DATABASE_URL", None)

    if neon_url:
        try:
            neon = load_neon(neon_url)
            # Data Neon menggantikan data CSV
            keys = ["tanggal", "cabang", "item"]
            neon_keys = set(
                map(tuple, neon[keys].astype(str).values)
            )
            csv_keys = data[keys].astype(str).apply(
                tuple, axis=1
            )
            data = data[~csv_keys.isin(neon_keys)]
            data = pd.concat([data, neon], ignore_index=True)

        except Exception:
            st.sidebar.warning(
                "Neon tidak terhubung."
            )

except Exception as e:
    st.error(f"Gagal membaca CSV: {e}")
    st.stop()

# ================= SIDEBAR =================
st.sidebar.title("Sambal Joelid")
page = st.sidebar.radio(
    "Halaman",
    [
        "Overview",
        "Tren Pemakaian Stok",
        "Performa Menu",
        "Pola Hari Operasional",
        "Kinerja Keuangan Menu"
    ]
)

branches = st.sidebar.multiselect(
    "Pilih Cabang",
    BRANCHES,
    default=BRANCHES
)

start_date = data["tanggal"].min().date()
end_date = data["tanggal"].max().date()

period = st.sidebar.date_input(
    "Periode",
    value=(start_date, end_date)
)

if len(period) == 2:
    start, end = period
else:
    start = end = period[0]

df = data[
    data["cabang"].isin(branches)
    & data["tanggal"].dt.date.between(start, end)
].copy()

if df.empty:
    st.warning("Tidak ada data pada filter yang dipilih.")
    st.stop()

# ================= OVERVIEW =================
if page == "Overview":

    st.header("Ringkasan Operasional")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Pemakaian", f"{df['pemakaian'].sum():,.0f} unit")
    c2.metric("Jumlah Menu", df["item"].nunique())
    c3.metric("Jumlah Cabang", df["cabang"].nunique())
    c4.metric("Hari Tercatat", df["tanggal"].nunique())

    st.subheader("Pemakaian per Cabang")

    branch = df.groupby("cabang", as_index=False)["pemakaian"].sum()

    st.plotly_chart(
        px.bar(branch, x="cabang", y="pemakaian",
               text_auto=".0f", title="Total Pemakaian Stok"),
        use_container_width=True
    )

    st.subheader("5 Menu Teratas")

    top = (
        df.groupby("item", as_index=False)["pemakaian"]
        .sum()
        .nlargest(5, "pemakaian")
    )

    st.dataframe(top, use_container_width=True, hide_index=True)

# ================= TREN =================
elif page == "Tren Pemakaian Stok":

    st.header("Tren Pemakaian Stok")

    period_type = st.radio(
        "Tampilan",
        ["Harian", "Mingguan", "Bulanan"],
        horizontal=True
    )

    if period_type == "Harian":
        df["periode"] = df["tanggal"].dt.date
    elif period_type == "Mingguan":
        df["periode"] = df["tanggal"].dt.to_period("W").astype(str)
    else:
        df["periode"] = df["tanggal"].dt.to_period("M").astype(str)

    trend = df.groupby("periode", as_index=False)["pemakaian"].sum()

    st.metric("Total Pemakaian", f"{trend['pemakaian'].sum():,.0f} unit")
    st.metric("Rata-rata Pemakaian", f"{trend['pemakaian'].mean():,.1f} unit")

    st.plotly_chart(
        px.line(
            trend, x="periode", y="pemakaian",
            markers=True, title="Perubahan Pemakaian Stok"
        ),
        use_container_width=True
    )

    st.dataframe(trend, use_container_width=True, hide_index=True)

# ================= PERFORMA MENU =================
elif page == "Performa Menu":

    st.header("Performa Menu")

    ranking = (
        df.groupby("item", as_index=False)["pemakaian"]
        .sum()
        .sort_values("pemakaian", ascending=False)
    )

    c1, c2 = st.columns(2)

    c1.metric("Menu Terbanyak", ranking.iloc[0]["item"])
    c2.metric("Menu Paling Sedikit", ranking.iloc[-1]["item"])

    pilihan = st.radio(
        "Urutan Menu",
        ["Terbanyak", "Paling Sedikit"],
        horizontal=True
    )

    if pilihan == "Terbanyak":
        chart = ranking.head(10)
    else:
        chart = ranking.tail(10)

    st.plotly_chart(
        px.bar(
            chart.sort_values("pemakaian"),
            x="pemakaian", y="item",
            orientation="h", text_auto=".0f",
            title="Pemakaian Menu"
        ),
        use_container_width=True
    )

    st.dataframe(ranking, use_container_width=True, hide_index=True)

# ================= POLA HARI =================
elif page == "Pola Hari Operasional":

    st.header("Pola Hari Operasional")

    df["hari"] = df["tanggal"].dt.day_name()

    hari_map = {
        "Monday": "Senin",
        "Tuesday": "Selasa",
        "Wednesday": "Rabu",
        "Thursday": "Kamis",
        "Friday": "Jumat",
        "Saturday": "Sabtu",
        "Sunday": "Minggu"
    }

    df["hari"] = df["hari"].map(hari_map)

    daily = df.groupby(
        ["tanggal", "cabang", "hari"],
        as_index=False
    )["pemakaian"].sum()

    summary = daily.groupby("hari", as_index=False).agg(
        rata_rata=("pemakaian", "mean"),
        total=("pemakaian", "sum")
    )

    urutan = ["Senin", "Selasa", "Rabu", "Kamis",
              "Jumat", "Sabtu", "Minggu"]

    summary["hari"] = pd.Categorical(
        summary["hari"], categories=urutan, ordered=True
    )

    summary = summary.sort_values("hari")

    st.metric(
        "Hari dengan Pemakaian Tertinggi",
        summary.loc[summary["rata_rata"].idxmax(), "hari"]
    )

    st.plotly_chart(
        px.bar(
            summary, x="hari", y="rata_rata",
            text_auto=".1f",
            title="Rata-rata Pemakaian per Hari"
        ),
        use_container_width=True
    )

    st.dataframe(summary, use_container_width=True, hide_index=True)

# ================= KEUANGAN =================
elif page == "Kinerja Keuangan Menu":

    st.header("Kinerja Keuangan Menu")

    sumber = st.radio(
        "Sumber Data",
        ["Estimasi Historis", "Operasional Neon"],
        horizontal=True
    )

    if sumber == "Estimasi Historis":
        finance = df[df["sumber"] == "CSV"].copy()
    else:
        finance = df[df["sumber"] == "Neon"].copy()

    if finance.empty:
        st.info("Belum ada data keuangan untuk sumber ini.")
        st.stop()

    summary = finance.groupby("item", as_index=False).agg(
        omzet=("omzet", "sum"),
        laba=("laba", "sum")
    )

    summary["margin"] = (
        summary["laba"] / summary["omzet"] * 100
    ).replace([float("inf"), -float("inf")], 0)

    c1, c2, c3 = st.columns(3)

    total_omzet = summary["omzet"].sum()
    total_laba = summary["laba"].sum()
    margin = total_laba / total_omzet * 100 if total_omzet else 0

    c1.metric("Total Omzet", f"Rp{total_omzet:,.0f}")
    c2.metric("Total Laba", f"Rp{total_laba:,.0f}")
    c3.metric("Margin", f"{margin:.1f}%")

    st.plotly_chart(
        px.bar(
            summary.nlargest(10, "omzet"),
            x="omzet", y="item",
            orientation="h",
            title="10 Menu dengan Omzet Terbesar"
        ),
        use_container_width=True
    )

    st.dataframe(summary, use_container_width=True, hide_index=True)

    if sumber == "Estimasi Historis":
        st.caption("Nilai keuangan merupakan estimasi dari dataset historis.")
    else:
        st.caption("Nilai keuangan berasal dari laporan operasional Neon.")
