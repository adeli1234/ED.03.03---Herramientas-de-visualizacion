import pandas as pd
import matplotlib.pyplot as plt
import requests
import streamlit as st
import time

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

URL_BASE = "https://api.rawg.io/api/games"


class ErrorAPI(Exception):
    """Error controlado al consultar o validar la respuesta de la API."""


def obtener_token():
    try:
        token = str(st.secrets["mi_token"]).strip()
    except Exception:
        return None
    if not token or token == "AQUI_VA_TU_TOKEN":
        return None
    return token


@st.cache_data(ttl=3600, show_spinner="Consultando datos de RAWG API...")
def cargar_y_limpiar_datos(token):
    registros = []

    for pagina in range(1, 7):
        parametros = {
            "key": token,
            "page": pagina,
            "page_size": 40,
            "dates": "2015-01-01,2024-12-31",
            "ordering": "-added"
        }
        try:
            resp = requests.get(URL_BASE, params=parametros, timeout=15)
        except requests.exceptions.Timeout:
            raise ErrorAPI("Tiempo de espera agotado al consultar la API de RAWG. Intenta de nuevo más tarde.")
        except requests.exceptions.RequestException:
            raise ErrorAPI("No se pudo establecer conexión con la API de RAWG. Verifica tu red e intenta de nuevo.")

        if resp.status_code in (401, 403):
            raise ErrorAPI("La API rechazó el token configurado (HTTP 401/403). Verifica `mi_token` en tus Secrets.")
        if resp.status_code == 429:
            raise ErrorAPI("Se superó el límite temporal de peticiones de la API (HTTP 429). Intenta más tarde.")
        if resp.status_code != 200:
            raise ErrorAPI(f"La API de RAWG respondió con error HTTP {resp.status_code}.")

        content_type = (resp.headers.get("Content-Type") or "").lower()
        if "json" not in content_type:
            raise ErrorAPI("La respuesta de la API no tiene formato JSON válido.")

        try:
            payload = resp.json()
        except ValueError:
            raise ErrorAPI("No se pudo interpretar la respuesta JSON de la API.")

        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise ErrorAPI("La estructura JSON recibida de la API no contiene el campo esperado `results`.")

        registros.extend(payload["results"])
        if pagina < 6:
            time.sleep(0.15)

    if not registros:
        raise ErrorAPI("La API no devolvió registros para los parámetros solicitados.")

    filas = []
    for juego in registros:
        plataformas = juego.get("platforms") or []
        plat_nombre = None
        if plataformas and isinstance(plataformas[0], dict):
            plat_obj = plataformas[0].get("platform")
            if isinstance(plat_obj, dict):
                plat_nombre = plat_obj.get("name")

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

    return df_limpio, total_inicial, nulos_reporte


# ==========================================
# 1. VALIDACIÓN DE TOKEN Y CARGA CON CACHÉ
# ==========================================
st.title("Análisis Interactivo de Videojuegos (RAWG API)")

TOKEN = obtener_token()
if not TOKEN:
    st.error(
        "Falta configurar el token de la API (`mi_token`). "
        "Agrégalo en `.streamlit/secrets.toml` (local) o en la sección Secrets de Streamlit Cloud."
    )
    st.stop()

try:
    df, total_inicial, nulos_reporte = cargar_y_limpiar_datos(TOKEN)
except ErrorAPI as err:
    st.error(str(err))
    st.stop()
except Exception:
    st.error("Ocurrió un error inesperado al procesar los datos de la API.")
    st.stop()

if df.empty:
    st.warning("No quedaron registros utilizables después de la limpieza de datos.")
    st.stop()

# ==========================================
# 2. BARRA LATERAL (FILTROS E INTERACCIÓN)
# ==========================================
st.sidebar.header("Filtros del Dashboard")

anios_disponibles = sorted(df["anio"].unique())
if len(anios_disponibles) > 1:
    rango_anios = st.sidebar.slider(
        "Rango de años de lanzamiento",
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
st.caption(
    f"Origen de datos: RAWG API (consulta en caché) | "
    f"Registros limpios totales: {len(df)} de {total_inicial} crudos"
)

if df_filtrado.empty:
    st.warning("No hay videojuegos que coincidan con los filtros seleccionados en el rango elegido. Ajusta la barra lateral.")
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
    st.subheader("¿Cómo se reparten las calificaciones de los usuarios? ¿Hay casos extremos?")
    fig, ax = plt.subplots(figsize=(9, 4.2))
    bins = 12 if df_filtrado["rating"].nunique() > 1 else 1
    n, _, patches = ax.hist(df_filtrado["rating"], bins=bins, color=GRIS_CONTEXTO, edgecolor="white")
    if len(patches) > 0:
        patches[n.argmax()].set_facecolor(AZUL_DESTACADO)
    mediana_r = df_filtrado["rating"].median()
    min_r = df_filtrado["rating"].min()
    max_r = df_filtrado["rating"].max()
    ax.axvline(mediana_r, color=COLOR_ACENTO, linestyle="--", linewidth=2, label=f"Mediana: {mediana_r:.2f} estrellas")
    ax.set_title(
        f"La mayoría de los juegos se concentran alrededor de {mediana_r:.2f} estrellas (rango {min_r:.2f}–{max_r:.2f})",
        fontsize=11,
        fontweight="bold",
        pad=10
    )
    ax.set_xlabel("Calificación de usuarios (estrellas, escala 0 a 5)")
    ax.set_ylabel("Cantidad de videojuegos (títulos)")
    ax.legend(frameon=False)
    plt.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

# --- TAB 2: COMPARACIÓN ---
with tab2:
    st.subheader("¿Qué plataforma principal tiene mayor puntuación en Metacritic y cuál se comporta distinto?")
    resumen_plat = df_filtrado.groupby("plataforma_grupo")["metacritic"].median().sort_values(ascending=True)
    colores_b = [AZUL_DESTACADO if v == resumen_plat.max() else GRIS_CONTEXTO for v in resumen_plat]

    fig, ax = plt.subplots(figsize=(9, 4.2))
    barras = ax.barh(resumen_plat.index, resumen_plat.values, color=colores_b)
    for barra in barras:
        w = barra.get_width()
        ax.text(w + 0.8, barra.get_y() + barra.get_height() / 2, f"{w:.1f} pts", va="center", fontsize=9)
    ax.set_xlim(0, 112)
    ax.set_title(
        f"{resumen_plat.idxmax()} lidera la puntuación mediana de crítica con {resumen_plat.max():.1f} puntos",
        fontsize=11,
        fontweight="bold",
        pad=10
    )
    ax.set_xlabel("Mediana de puntuación Metacritic (puntos, escala 0 a 100)")
    ax.set_ylabel("Plataforma principal (consola o PC)")
    plt.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

# --- TAB 3: RELACIÓN ---
with tab3:
    st.subheader("¿La puntuación de la crítica y la calificación de los usuarios se mueven juntas?")
    corr = df_filtrado["metacritic"].corr(df_filtrado["rating"]) if len(df_filtrado) > 1 else float("nan")
    if pd.isna(corr):
        titulo_relacion = "No hay suficiente variación en la selección para calcular correlación lineal"
    elif corr >= 0.3:
        titulo_relacion = f"A mayor puntuación de crítica sube la calificación de usuarios (r = {corr:.2f})"
    elif corr <= -0.3:
        titulo_relacion = f"A mayor puntuación de crítica baja la calificación de usuarios (r = {corr:.2f})"
    else:
        titulo_relacion = f"La relación lineal entre crítica y usuarios es débil en esta selección (r = {corr:.2f})"

    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.scatter(df_filtrado["metacritic"], df_filtrado["rating"], color=GRIS_CONTEXTO, alpha=0.75, s=45, label="Resto de títulos")
    destacados = df_filtrado[(df_filtrado["metacritic"] >= 90) & (df_filtrado["rating"] >= 4.4)]
    if not destacados.empty:
        ax.scatter(
            destacados["metacritic"],
            destacados["rating"],
            color=AZUL_DESTACADO,
            s=65,
            label="Éxito unánime (Metacritic ≥ 90 y Rating ≥ 4.4)"
        )
    ax.set_title(titulo_relacion, fontsize=11, fontweight="bold", pad=10)
    ax.set_xlabel("Puntuación de la crítica en Metacritic (puntos, escala 0 a 100)")
    ax.set_ylabel("Calificación de usuarios (estrellas, escala 0 a 5)")
    ax.legend(frameon=False, loc="lower right")
    plt.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

# --- TAB 4: EVOLUCIÓN ---
with tab4:
    st.subheader("¿Cómo cambió el tiempo promedio de juego a lo largo de los años?")
    evolucion = df_filtrado.groupby("anio")["playtime"].mean()

    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.plot(evolucion.index, evolucion.values, color=AZUL_DESTACADO, marker="o", linewidth=2.5)
    if not evolucion.empty:
        anio_pico = evolucion.idxmax()
        val_pico = evolucion.max()
        ymax = max(val_pico * 1.28, 1.0)
        ax.set_ylim(0, ymax)
        ha_texto = "right" if len(evolucion) > 1 and anio_pico == evolucion.index.max() else "center"
        ax.annotate(
            f"Pico en {anio_pico}: {val_pico:.1f} hrs",
            xy=(anio_pico, val_pico),
            xytext=(0, 12),
            textcoords="offset points",
            arrowprops=dict(arrowstyle="->", color=COLOR_ACENTO, lw=1.5),
            fontweight="bold",
            color=AZUL_DESTACADO,
            ha=ha_texto,
            va="bottom"
        )
        titulo_evolucion = (
            f"En {anio_pico} el tiempo promedio de juego fue de {val_pico:.1f} horas"
            if len(evolucion) == 1
            else f"El tiempo promedio de juego alcanzó su pico en {anio_pico} con {val_pico:.1f} horas"
        )
    else:
        titulo_evolucion = "Sin datos suficientes para evaluar la evolución temporal"

    ax.set_xticks(list(evolucion.index))
    ax.set_title(titulo_evolucion, fontsize=11, fontweight="bold", pad=10)
    ax.set_xlabel("Año de lanzamiento (año)")
    ax.set_ylabel("Tiempo promedio de juego (horas)")
    plt.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

# --- TAB 5: AUDITORÍA DE LIMPIEZA Y TABLA ---
with tab5:
    st.subheader("Auditoría de limpieza de datos y tabla exploratoria")
    c1, c2 = st.columns([1, 2])
    with c1:
        st.markdown("**Valores nulos antes de limpiar:**")
        st.dataframe(nulos_reporte.rename("Registros nulos"), width="stretch")
    with c2:
        st.markdown("**Vista previa de registros limpios filtrados:**")
        st.dataframe(
            df_filtrado[["nombre", "anio", "plataforma_grupo", "rating", "metacritic", "playtime", "conteo_resenas"]],
            width="stretch"
        )
