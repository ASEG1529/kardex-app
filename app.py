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


def init_db(seed_random=True):
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        DROP TABLE IF EXISTS movimientos;
        DROP TABLE IF EXISTS productos;

        CREATE TABLE productos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE,
            categoria TEXT NOT NULL,
            precio REAL NOT NULL CHECK (precio >= 0)
        );

        CREATE TABLE movimientos (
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

    if seed_random:
        cur.execute("SELECT id FROM productos")
        ids_productos = [row[0] for row in cur.fetchall()]
        movs = []
        for _ in range(35):
            pid = random.choice(ids_productos)
            tipo = random.choice(["ENTRADA", "SALIDA"])
            cant = random.randint(1, 12)
            fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            movs.append((pid, tipo, cant, fecha))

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
    init_db(seed_random=True)

# Barra lateral: resetear con datos aleatorios
with st.sidebar:
    st.header("Base de Datos")
    if st.button("Regenerar datos aleatorios"):
        init_db(seed_random=True)
        st.rerun()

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
