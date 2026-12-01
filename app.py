import os
import json
import time
import urllib3
import requests
import pandas as pd
import matplotlib.pyplot as plt
import streamlit as st

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# CONFIGURACIÓN DE LA PÁGINA
# ==========================================
st.set_page_config(
    page_title="Dashboard RAWG API - Herramientas de Visualización",
    page_icon="🎮",
    layout="wide"
)

# Paleta oficial del curso
GRIS_CONTEXTO = "#B9C3D1"
AZUL_DESTACADO = "#1C4C9A"
COLOR_ACENTO = "#E69F00"

plt.rcParams["axes.spines.top"] = False
plt.rcParams["axes.spines.right"] = False

# ==========================================
# 1. CARGA DE DATOS (LOCAL O API CON TOKEN)
# ==========================================
ARCHIVO_JSON = "respuesta.json"
ARCHIVO_TOKEN = "token.txt"
URL_BASE = "https://api.rawg.io/api/games"

def obtener_token():
    if os.path.exists(ARCHIVO_TOKEN):
        with open(ARCHIVO_TOKEN, "r", encoding="utf-8") as f:
            t = f.read().strip()
            if len(t) >= 15:
                return t
    if os.environ.get("RAWG_API_KEY"):
        return os.environ.get("RAWG_API_KEY").strip()
    try:
        if "RAWG_API_KEY" in st.secrets:
            return st.secrets["RAWG_API_KEY"].strip()
    except Exception:
        pass
    return None

@st.cache_data
def cargar_y_limpiar_datos(forzar_api=False):
    registros = []

    if os.path.exists(ARCHIVO_JSON) and os.path.getsize(ARCHIVO_JSON) > 0 and not forzar_api:
        with open(ARCHIVO_JSON, "r", encoding="utf-8") as f:
            contenido = json.load(f)
        registros = contenido["results"] if isinstance(contenido, dict) and "results" in contenido else contenido
        fuente = "Archivo local en caché (respuesta.json)"
    else:
        token = obtener_token()
        if not token:
            st.error("No se encontró un token válido en 'token.txt' ni en secretos/variables de entorno.")
            st.stop()

        for pagina in range(1, 7):
            parametros = {
                "key": token,
                "page": pagina,
                "page_size": 40,
                "dates": "2015-01-01,2024-12-31",
                "ordering": "-added"
            }
            resp = requests.get(URL_BASE, params=parametros, timeout=15, verify=False)
            if resp.status_code != 200:
                st.error(f"Error HTTP {resp.status_code} al consultar la API.")
                st.stop()
            if "json" not in (resp.headers.get("Content-Type") or "").lower():
                st.error("La respuesta recibida no tiene formato JSON válido.")
                st.stop()

            registros.extend(resp.json().get("results", []))
            time.sleep(0.3)

        with open(ARCHIVO_JSON, "w", encoding="utf-8") as f:
            json.dump(registros, f, ensure_ascii=False, indent=2)
        fuente = "Consulta directa a RAWG API (guardada en respuesta.json)"

    if not registros:
        st.error("El archivo 'respuesta.json' no contiene registros válidos.")
        st.stop()

    filas = []
    for juego in registros:
        plataformas = juego.get("platforms") or []
        plat_nombre = plataformas[0]["platform"]["name"] if plataformas else None
        filas.append({
            "nombre": juego.get("name"),
            "fecha_lanzamiento": juego.get("released"),
            "rating": juego.get("rating"),
            "metacritic": juego.get("metacritic"),
            "playtime": juego.get("playtime"),
            "conteo_resenas": juego.get("ratings_count"),
            "plataforma": plat_nombre
        })

    df_crudo = pd.DataFrame(filas)
    total_inicial = len(df_crudo)
    nulos_reporte = df_crudo.isnull().sum()

    df_crudo["fecha_lanzamiento"] = pd.to_datetime(df_crudo["fecha_lanzamiento"], errors="coerce")
    for col in ["rating", "metacritic", "playtime", "conteo_resenas"]:
        df_crudo[col] = pd.to_numeric(df_crudo[col], errors="coerce")

    df_limpio = df_crudo.dropna(
        subset=["fecha_lanzamiento", "rating", "metacritic", "playtime", "plataforma"]
    ).copy()
    df_limpio["anio"] = df_limpio["fecha_lanzamiento"].dt.year

    top_5_plat = df_limpio["plataforma"].value_counts().nlargest(5).index
    df_limpio["plataforma_grupo"] = df_limpio["plataforma"].apply(
        lambda x: x if x in top_5_plat else "Otras"
    )

    return df_limpio, total_inicial, nulos_reporte, fuente

# ==========================================
# 2. BARRA LATERAL (FILTROS E INTERACCIÓN)
# ==========================================
st.sidebar.header("Filtros del Dashboard")

df, total_inicial, nulos_reporte, fuente_datos = cargar_y_limpiar_datos()

if df.empty:
    st.error("No quedaron registros utilizables después de la limpieza de datos.")
    st.stop()

anios_disponibles = sorted(df["anio"].unique())
if len(anios_disponibles) > 1:
    rango_anios = st.sidebar.slider(
        "Rango de año de lanzamiento",
        min_value=int(min(anios_disponibles)),
        max_value=int(max(anios_disponibles)),
        value=(int(min(anios_disponibles)), int(max(anios_disponibles)))
    )
else:
    anio_unico = int(anios_disponibles[0])
    rango_anios = (anio_unico, anio_unico)
    st.sidebar.info(f"Año único disponible: {anio_unico}")

plataformas_opciones = sorted(df["plataforma_grupo"].unique())
plataformas_sel = st.sidebar.multiselect(
    "Plataformas principales",
    options=plataformas_opciones,
    default=plataformas_opciones
)

metacritic_min = st.sidebar.slider(
    "Puntuación mínima en Metacritic (pts)",
    min_value=0,
    max_value=100,
    value=0
)

if st.sidebar.button("Actualizar desde API (consumir peticiones)"):
    st.cache_data.clear()
    df, total_inicial, nulos_reporte, fuente_datos = cargar_y_limpiar_datos(forzar_api=True)
    st.sidebar.success("Datos actualizados desde la API.")

# Aplicar filtros al DataFrame
df_filtrado = df[
    (df["anio"] >= rango_anios[0]) &
    (df["anio"] <= rango_anios[1]) &
    (df["plataforma_grupo"].isin(plataformas_sel)) &
    (df["metacritic"] >= metacritic_min)
].copy()

# ==========================================
# 3. ENCABEZADO Y TARJETAS DE MÉTRICAS (KPIs)
# ==========================================
st.title("Análisis Interactivo de Videojuegos (RAWG API)")
st.caption(f"Origen de datos: {fuente_datos} | Registros limpios totales: {len(df)} de {total_inicial} crudos")

if df_filtrado.empty:
    st.warning("No hay videojuegos que coincidan con los filtros seleccionados. Ajusta la barra lateral.")
    st.stop()

col1, col2, col3, col4 = st.columns(4)
col1.metric("Juegos filtrados", f"{len(df_filtrado)}")
col2.metric("Mediana Rating Usuarios", f"{df_filtrado['rating'].median():.2f} / 5.0")
col3.metric("Mediana Metacritic", f"{df_filtrado['metacritic'].median():.1f} / 100")
col4.metric("Promedio Tiempo Juego", f"{df_filtrado['playtime'].mean():.1f} hrs")

st.divider()

# ==========================================
# 4. PESTAÑAS CON LAS CUATRO GRÁFICAS
# ==========================================
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "1. Distribución (Rating)",
    "2. Comparación (Plataformas)",
    "3. Relación (Crítica vs Usuarios)",
    "4. Evolución (Horas de juego)",
    "Datos y Limpieza"
])

# --- TAB 1: DISTRIBUCIÓN ---
with tab1:
    st.subheader("¿Cómo se distribuyen las calificaciones de los usuarios?")
    fig, ax = plt.subplots(figsize=(9, 4.2))
    n, bins, patches = ax.hist(df_filtrado["rating"], bins=12, color=GRIS_CONTEXTO, edgecolor="white")
    if len(patches) > 0:
        patches[n.argmax()].set_facecolor(AZUL_DESTACADO)
    mediana_r = df_filtrado["rating"].median()
    ax.axvline(mediana_r, color=COLOR_ACENTO, linestyle="--", linewidth=2, label=f"Mediana: {mediana_r:.2f} estrellas")
    ax.set_title("La mayoría de los juegos populares se concentran alrededor de la mediana", fontsize=12, fontweight="bold")
    ax.set_xlabel("Calificación de usuarios (estrellas, escala 0 a 5)")
    ax.set_ylabel("Cantidad de videojuegos (títulos)")
    ax.legend(frameon=False)
    plt.tight_layout()
    st.pyplot(fig)

# --- TAB 2: COMPARACIÓN ---
with tab2:
    st.subheader("¿Qué plataforma principal reúne la mayor mediana en Metacritic?")
    resumen_plat = df_filtrado.groupby("plataforma_grupo")["metacritic"].median().sort_values(ascending=True)
    colores_b = [AZUL_DESTACADO if v == resumen_plat.max() else GRIS_CONTEXTO for v in resumen_plat]

    fig, ax = plt.subplots(figsize=(9, 4.2))
    barras = ax.barh(resumen_plat.index, resumen_plat.values, color=colores_b)
    for barra in barras:
        w = barra.get_width()
        ax.text(w + 0.8, barra.get_y() + barra.get_height() / 2, f"{w:.1f} pts", va="center", fontsize=9)
    ax.set_xlim(0, 105)
    ax.set_title(f"{resumen_plat.idxmax()} lidera la puntuación mediana de crítica con {resumen_plat.max():.1f} puntos", fontsize=12, fontweight="bold")
    ax.set_xlabel("Mediana de puntuación Metacritic (puntos, escala 0 a 100)")
    ax.set_ylabel("Plataforma principal")
    plt.tight_layout()
    st.pyplot(fig)

# --- TAB 3: RELACIÓN ---
with tab3:
    st.subheader("¿Existe relación entre la puntuación de la crítica y la de los usuarios?")
    corr = df_filtrado["metacritic"].corr(df_filtrado["rating"]) if len(df_filtrado) > 1 else 0.0

    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.scatter(df_filtrado["metacritic"], df_filtrado["rating"], color=GRIS_CONTEXTO, alpha=0.75, s=45, label="Resto de títulos")
    destacados = df_filtrado[(df_filtrado["metacritic"] >= 90) & (df_filtrado["rating"] >= 4.4)]
    if not destacados.empty:
        ax.scatter(destacados["metacritic"], destacados["rating"], color=AZUL_DESTACADO, s=65, label="Éxito unánime (Metacritic ≥ 90 y Rating ≥ 4.4)")
    ax.set_title(f"A mayor puntuación de crítica sube la calificación de usuarios (r = {corr:.2f})", fontsize=12, fontweight="bold")
    ax.set_xlabel("Puntuación de la crítica en Metacritic (puntos, escala 0 a 100)")
    ax.set_ylabel("Calificación de usuarios (estrellas, escala 0 a 5)")
    ax.legend(frameon=False, loc="lower right")
    plt.tight_layout()
    st.pyplot(fig)

# --- TAB 4: EVOLUCIÓN ---
with tab4:
    st.subheader("¿Cómo ha evolucionado el promedio de horas de juego a lo largo de los años?")
    evolucion = df_filtrado.groupby("anio")["playtime"].mean()

    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.plot(evolucion.index, evolucion.values, color=AZUL_DESTACADO, marker="o", linewidth=2.5)
    if not evolucion.empty:
        anio_pico = evolucion.idxmax()
        val_pico = evolucion.max()
        ax.annotate(
            f"Pico en {anio_pico}: {val_pico:.1f} hrs",
            xy=(anio_pico, val_pico),
            xytext=(anio_pico, val_pico + (evolucion.max() * 0.08)),
            arrowprops=dict(arrowstyle="->", color=COLOR_ACENTO, lw=1.5),
            fontweight="bold",
            color=AZUL_DESTACADO,
            ha="center"
        )
    ax.set_xticks(evolucion.index)
    ax.set_title("Evolución anual del tiempo promedio de juego en títulos populares", fontsize=12, fontweight="bold")
    ax.set_xlabel("Año de lanzamiento (año)")
    ax.set_ylabel("Tiempo promedio de juego (horas)")
    plt.tight_layout()
    st.pyplot(fig)

# --- TAB 5: AUDITORÍA DE LIMPIEZA Y TABLA ---
with tab5:
    st.subheader("Auditoría de limpieza de datos y tabla exploratoria")
    c1, c2 = st.columns([1, 2])
    with c1:
        st.markdown("**Valores nulos antes de limpiar:**")
        st.dataframe(nulos_reporte.rename("Registros nulos"), use_container_width=True)
    with c2:
        st.markdown("**Vista previa de registros limpios filtrados:**")
        st.dataframe(
            df_filtrado[["nombre", "anio", "plataforma_grupo", "rating", "metacritic", "playtime", "conteo_resenas"]],
            use_container_width=True
        )