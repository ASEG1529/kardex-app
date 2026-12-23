import sqlite3
import random
from datetime import datetime
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Kardex Relacional", layout="wide")
st.title("📦 Kardex Interactivo con FOREIGN KEY")

DB_NAME = "kardex_fk.db"


def get_conn():
    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(seed_random_movs=True):
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS productos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE,
            categoria TEXT NOT NULL,
            precio REAL NOT NULL CHECK (precio >= 0)
        );

        CREATE TABLE IF NOT EXISTS movimientos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            producto_id INTEGER NOT NULL,
            tipo TEXT NOT NULL CHECK (tipo IN ('ENTRADA', 'SALIDA')),
            cantidad INTEGER NOT NULL CHECK (cantidad > 0),
            fecha TEXT NOT NULL,
            FOREIGN KEY (producto_id) REFERENCES productos(id)
                ON DELETE RESTRICT
                ON UPDATE CASCADE
        );
        """
    )

    # Insertar productos por defecto solo si la tabla está vacía
    cur.execute("SELECT COUNT(*) FROM productos")
    total_prods = cur.fetchone()[0]

    if total_prods == 0:
        productos_iniciales = [
            ("Laptop Pro", "Electrónica", 1200.00),
            ("Mouse Inalámbrico", "Accesorios", 25.50),
            ("Teclado Mecánico", "Accesorios", 85.00),
            ("Monitor 27\"", "Electrónica", 320.00),
            ("Silla Ergonómica", "Muebles", 250.00),
        ]
        cur.executemany(
            "INSERT INTO productos (nombre, categoria, precio) VALUES (?, ?, ?)",
            productos_iniciales,
        )

    if seed_random_movs:
        cur.execute("DELETE FROM movimientos")
        cur.execute("SELECT id FROM productos")
        ids_productos = [row[0] for row in cur.fetchall()]
        stock_sim = {pid: 0 for pid in ids_productos}
        movs = []

        # Stock base de ENTRADA por producto para evitar negativos al simular
        for pid in ids_productos:
            cant_base = random.randint(15, 40)
            stock_sim[pid] += cant_base
            movs.append((pid, "ENTRADA", cant_base, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

        # Movimientos aleatorios respetando el stock simulado
        for _ in range(35):
            pid = random.choice(ids_productos)
            tipo = random.choice(["ENTRADA", "SALIDA"])
            fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            if tipo == "SALIDA" and stock_sim[pid] > 0:
                cant = random.randint(1, min(12, stock_sim[pid]))
                stock_sim[pid] -= cant
                movs.append((pid, "SALIDA", cant, fecha))
            else:
                cant = random.randint(1, 12)
                stock_sim[pid] += cant
                movs.append((pid, "ENTRADA", cant, fecha))

        cur.executemany(
            "INSERT INTO movimientos (producto_id, tipo, cantidad, fecha) VALUES (?, ?, ?, ?)",
            movs,
        )

    conn.commit()
    conn.close()


def cargar_datos():
    conn = get_conn()
    query = """
        SELECT
            m.id AS mov_id,
            m.fecha,
            p.id AS producto_id,
            p.nombre AS producto,
            p.categoria,
            p.precio,
            m.tipo,
            m.cantidad,
            CASE WHEN m.tipo = 'ENTRADA' THEN m.cantidad ELSE -m.cantidad END AS delta_stock
        FROM movimientos m
        JOIN productos p ON m.producto_id = p.id
        ORDER BY m.id DESC
    """
    df = pd.read_sql_query(query, conn)
    productos_df = pd.read_sql_query("SELECT id, nombre, categoria, precio FROM productos ORDER BY nombre", conn)
    conn.close()
    return df, productos_df


# Inicializar BD la primera vez
try:
    conn = get_conn()
    conn.execute("SELECT 1 FROM movimientos LIMIT 1")
    conn.close()
except sqlite3.OperationalError:
    init_db(seed_random_movs=True)

# Barra lateral: regenerar movimientos conservando tus productos
with st.sidebar:
    st.header("Base de Datos")
    if st.button("Regenerar movimientos aleatorios"):
        init_db(seed_random_movs=True)
        st.rerun()

# Nuevo bloque: agregar tus propios productos
st.subheader("Agregar nuevo producto")
with st.form("form_producto", clear_on_submit=True):
    c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
    nuevo_nombre = c1.text_input("Nombre del producto", placeholder="Ej. Helado de Coco")
    nueva_cat = c2.text_input("Categoría", placeholder="Ej. Postres")
    nuevo_precio = c3.number_input("Precio unitario", min_value=0.0, value=1.50, step=0.25)
    guardar_prod = c4.form_submit_button("Añadir producto")

    if guardar_prod:
        nombre_limpio = nuevo_nombre.strip()
        cat_limpia = nueva_cat.strip() or "General"
        if not nombre_limpio:
            st.warning("Escribe un nombre para el producto.")
        else:
            try:
                conn = get_conn()
                conn.execute(
                    "INSERT INTO productos (nombre, categoria, precio) VALUES (?, ?, ?)",
                    (nombre_limpio, cat_limpia, float(nuevo_precio)),
                )
                conn.commit()
                conn.close()
                st.success(f"Producto '{nombre_limpio}' agregado.")
                st.rerun()
            except sqlite3.IntegrityError:
                st.error("Ese producto ya existe (el nombre debe ser único).")

st.markdown("---")

df_movs, df_prods = cargar_datos()

# Calcular stock por producto (incluyendo productos sin movimientos)
stock_df = df_prods.merge(
    df_movs.groupby("producto_id", as_index=False)["delta_stock"].sum(),
    left_on="id",
    right_on="producto_id",
    how="left",
)
stock_df["stock_actual"] = stock_df["delta_stock"].fillna(0).astype(int)
stock_df["valor_inventario"] = stock_df["stock_actual"] * stock_df["precio"]

# Formulario para registrar Entrada o Salida (usa FK producto_id)
st.subheader("Registrar movimiento (Kardex)")
opciones_prod = {f"{row['nombre']} (ID {row['id']})": int(row["id"]) for _, row in df_prods.iterrows()}

with st.form("form_kardex", clear_on_submit=True):
    col_a, col_b, col_c, col_d = st.columns([3, 2, 2, 2])
    prod_label = col_a.selectbox("Producto (FK)", list(opciones_prod.keys()))
    tipo_mov = col_b.selectbox("Tipo", ["ENTRADA", "SALIDA"])
    cantidad_mov = col_c.number_input("Cantidad", min_value=1, value=5, step=1)
    enviar = col_d.form_submit_button("Guardar")

    if enviar:
        pid_seleccionado = opciones_prod[prod_label]
        stock_actual_prod = int(stock_df.loc[stock_df["id"] == pid_seleccionado, "stock_actual"].iloc[0])

        if tipo_mov == "SALIDA" and cantidad_mov > stock_actual_prod:
            st.error(f"Stock insuficiente: solo hay {stock_actual_prod} unidades disponibles.")
        else:
            try:
                conn = get_conn()
                conn.execute(
                    "INSERT INTO movimientos (producto_id, tipo, cantidad, fecha) VALUES (?, ?, ?, ?)",
                    (pid_seleccionado, tipo_mov, int(cantidad_mov), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                )
                conn.commit()
                conn.close()
                st.success("Movimiento registrado.")
                st.rerun()
            except sqlite3.IntegrityError as e:
                st.error(f"Error de integridad (FK/CHECK): {e}")

st.markdown("---")

# Gráfica de stock actual y tabla resumen
col_g, col_t = st.columns([3, 2])

with col_g:
    fig = px.bar(
        stock_df,
        x="nombre",
        y="stock_actual",
        color="categoria",
        text="stock_actual",
        title="Stock Actual por Producto",
        labels={"nombre": "Producto", "stock_actual": "Unidades"},
    )
    st.plotly_chart(fig, use_container_width=True)

with col_t:
    st.subheader("Resumen de Stock")
    st.dataframe(
        stock_df[["id", "nombre", "categoria", "stock_actual", "valor_inventario"]],
        use_container_width=True,
        hide_index=True,
    )

st.subheader("Historial de Movimientos")
st.dataframe(
    df_movs[["mov_id", "fecha", "producto", "producto_id", "tipo", "cantidad"]],
    use_container_width=True,
    hide_index=True,
)
