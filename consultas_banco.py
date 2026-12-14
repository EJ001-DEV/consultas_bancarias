"""
Consultas de la base bancaria

Instalar:  python -m pip install pyodbc python-dotenv
Ejecutar:  python consultas_banco2.py

La conexión se configura en un archivo .env ubicado en la misma carpeta:
DB_SERVER, DB_DATABASE, DB_AUTH, DB_UID, DB_PWD, DB_TRUST_CERT, DB_DRIVER.
Si DB_UID o DB_PWD están vacíos, el programa los solicita.
"""
import getpass
import os
from datetime import date, timedelta
from pathlib import Path

import pyodbc
from dotenv import load_dotenv

# Obtener la ubicación del archivo Python
BASE_DIR = Path(__file__).resolve().parent

# Cargar las variables del archivo .env
load_dotenv(dotenv_path=BASE_DIR / ".env", override=False)

# Credenciales escritas por teclado: se piden una sola vez por ejecución
CREDENCIALES = {}


def obtener_conexion():
    server = os.getenv("DB_SERVER", "localhost")
    database = os.getenv("DB_DATABASE", "").strip()
    auth = os.getenv("DB_AUTH", "sql").lower()
    drivers = pyodbc.drivers()
    driver = os.getenv("DB_DRIVER") or next(
        (d for d in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server") if d in drivers), None
    )
    if not database:
        raise RuntimeError("Configura DB_DATABASE con el nombre de la base de datos definida en SQL Server.")
    if not driver or driver not in drivers:
        raise RuntimeError(f"No se encontró el driver ODBC configurado. Disponibles: {drivers}")
    trust = "yes" if os.getenv("DB_TRUST_CERT", "yes").lower() in ("yes", "true", "1", "si", "sí") else "no"
    cadena = (
        f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};"
        f"Encrypt=yes;TrustServerCertificate={trust};"
    )
    if auth == "windows":
        cadena += "Trusted_Connection=yes;"
    elif auth == "sql":
        uid = os.getenv("DB_UID", "").strip() or CREDENCIALES.get("uid") or input("Usuario SQL: ").strip()
        if not uid:
            raise RuntimeError("El usuario SQL no puede estar vacío.")
        pwd = os.getenv("DB_PWD") or CREDENCIALES.get("pwd") or getpass.getpass("Contraseña SQL: ")
        if not pwd:
            raise RuntimeError("La contraseña SQL no puede estar vacía.")
        # Las llaves permiten contraseñas que contengan ; u otros símbolos
        cadena += "UID={%s};PWD={%s};" % (uid.replace("}", "}}"), pwd.replace("}", "}}"))
    else:
        raise ValueError("DB_AUTH debe ser 'windows' o 'sql'.")
    conexion = pyodbc.connect(cadena, timeout=15)#conectar a la BD con un timeout de 15 segundos
    if auth == "sql":
        CREDENCIALES.update(uid=uid, pwd=pwd)  # solo se guardan si conectó
    return conexion


def imprimir(cursor):
    if cursor.description is None:
        print("Sin conjunto de resultados.")
        return
    cols = [c[0] for c in cursor.description]
    rows = cursor.fetchall()
    widths = [min(max(len(str(c)), max((len(str(r[i] if r[i] is not None else "NULL")) for r in rows), default=0)), 36) for i, c in enumerate(cols)]
    def line(values):
        return " | ".join((str(v) if v is not None else "NULL")[:36].ljust(widths[i]) for i, v in enumerate(values))
    print(line(cols))
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(line(row))
    print(f"Registros: {len(rows)}")


# ---------------------------------------------------------------------------
# Parámetros de las consultas
# ---------------------------------------------------------------------------
def pedir_texto(mensaje):
    """Solicita un dato obligatorio."""
    valor = input(mensaje).strip()
    if not valor:
        raise ValueError("El parámetro está vacío; es obligatorio.")
    return valor


def pedir_fecha(mensaje):
    """Solicita una fecha obligatoria en formato AAAA-MM-DD."""
    valor = pedir_texto(f"{mensaje} (AAAA-MM-DD): ")
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise ValueError(f"'{valor}' no es una fecha válida. Use AAAA-MM-DD.") from None


def pass_param(opcion):
    """Pide los datos que necesita la opción y devuelve la tupla de parámetros,
    en el mismo orden en que aparecen los signos ? en el SQL."""
    if opcion == "1":  # Q1: fecha de corte
        corte = pedir_fecha("Fecha de corte")
        return (corte, corte, corte)

    if opcion == "4":  # Q4: rango de fechas
        inicial = pedir_fecha("Fecha inicial")
        final = pedir_fecha("Fecha final")
        if final < inicial:
            raise ValueError("La fecha final no puede ser menor que la inicial.")
        # Se suma un día para incluir todas las horas de la fecha final
        return (inicial, final + timedelta(days=1))

    if opcion == "7":  # Q7: un cliente o todos
        valor = pedir_texto("ID del cliente (o escriba TODOS): ")
        if valor.upper() == "TODOS":
            return (1, 0)
        if not (valor.isascii() and valor.isdigit()):
            raise ValueError("El ID del cliente debe ser un número o la palabra TODOS.")
        return (0, int(valor))

    return ()  # Q2, Q3, Q5, Q6 y Q8 no llevan parámetros


CONSULTAS = [
("Q1 - Tarjetas activas próximas a vencer", """
SELECT t.id_tarjeta, t.numero_enmascarado, t.fecha_vencimiento,
       DATEDIFF(DAY, ?, t.fecha_vencimiento) AS dias_para_vencer
FROM Tarjeta AS t
WHERE t.estado = 'ACTIVA'
  AND t.fecha_vencimiento BETWEEN ? AND DATEADD(MONTH, 12, ?)
ORDER BY t.fecha_vencimiento;
"""),
("Q2 - Clientes con al menos tres familias de productos activos", """
SELECT c.id_cliente, pe.nombre + ' ' + pe.apellido AS cliente,
       COUNT(DISTINCT pr.id_producto) AS productos_activos,
       COUNT(DISTINCT pr.id_producto_tipo) AS familias_de_producto
FROM Producto_Interviniente AS pi
INNER JOIN Producto AS pr ON pr.id_producto = pi.id_producto
INNER JOIN Cliente AS c ON c.id_cliente = pi.id_cliente
INNER JOIN Persona AS pe ON pe.id_persona = c.id_persona
WHERE pr.estado = 'ACTIVO'
GROUP BY c.id_cliente, pe.nombre, pe.apellido
HAVING COUNT(DISTINCT pr.id_producto_tipo) >= 3
ORDER BY familias_de_producto DESC, productos_activos DESC;
"""),
("Q3 - Cuentas no operativas", """
SELECT cu.id_producto, cu.iban, cu.tipo_cuenta, cu.regimen,
       pr.cod_moneda, pr.estado, pr.fecha_apertura
FROM Cuenta AS cu
INNER JOIN Producto AS pr ON pr.id_producto = cu.id_producto
WHERE pr.estado <> 'ACTIVO'
ORDER BY pr.estado, cu.id_producto;
"""),
("Q4 - Operaciones realizadas con tarjetas por usuario", """
SELECT pt.fecha AS fecha_operacion, t.numero_enmascarado AS tarjeta,
       pe.nombre + ' ' + pe.apellido AS usuario_tarjeta, pi.rol,
       pm.id_producto AS producto_cargado, cm.nombre AS concepto,
       pt.descripcion, pm.monto, p.cod_moneda AS moneda
FROM Movimiento_Tarjeta AS mt
INNER JOIN Producto_Movimiento AS pm ON pm.id_movimiento = mt.id_movimiento
INNER JOIN Producto AS p ON p.id_producto = pm.id_producto
INNER JOIN Moneda AS mo ON mo.cod_moneda = p.cod_moneda
INNER JOIN Producto_Transaccion AS pt ON pt.id_transaccion = pm.id_transaccion
INNER JOIN Concepto_Movimiento AS cm ON cm.id_concepto = pm.id_concepto
INNER JOIN Tarjeta AS t ON t.id_tarjeta = mt.id_tarjeta
INNER JOIN Producto_Interviniente AS pi ON pi.id_interviniente = t.id_interviniente
INNER JOIN Cliente AS c ON c.id_cliente = pi.id_cliente
INNER JOIN Persona AS pe ON pe.id_persona = c.id_persona
WHERE pt.fecha >= ? AND pt.fecha < ?
ORDER BY pt.fecha;
"""),
("Q5 - Cuentas activas sin movimientos", """
SELECT cu.id_producto, cu.iban, pr.estado, pr.fecha_apertura,
       pe.nombre + ' ' + pe.apellido AS titular, pe.telefono
FROM Cuenta AS cu
INNER JOIN Producto AS pr ON pr.id_producto = cu.id_producto
INNER JOIN Producto_Interviniente AS pi
  ON pi.id_producto = cu.id_producto AND pi.rol = 'TITULAR'
INNER JOIN Cliente AS c ON c.id_cliente = pi.id_cliente
INNER JOIN Persona AS pe ON pe.id_persona = c.id_persona
LEFT JOIN Producto_Movimiento AS pm ON pm.id_producto = cu.id_producto
WHERE pm.id_movimiento IS NULL AND pr.estado = 'ACTIVO'
ORDER BY pr.fecha_apertura;
"""),
("Q6 - Clientes con score superior al promedio de su sucursal", """
SELECT c.id_cliente, pe.nombre + ' ' + pe.apellido AS cliente,
       s.nombre AS sucursal, c.score_crediticio,
       (SELECT CAST(AVG(c2.score_crediticio * 1.0) AS DECIMAL(6,2))
        FROM Cliente AS c2 WHERE c2.id_sucursal = c.id_sucursal) AS promedio_sucursal
FROM Cliente AS c
INNER JOIN Persona AS pe ON pe.id_persona = c.id_persona
INNER JOIN Sucursal AS s ON s.id_sucursal = c.id_sucursal
WHERE c.score_crediticio >
      (SELECT AVG(c2.score_crediticio * 1.0)
       FROM Cliente AS c2 
       WHERE c2.id_sucursal = c.id_sucursal)
ORDER BY s.nombre, c.score_crediticio DESC;
"""),
("Q7 - Uso, deuda y disponible de líneas de crédito", """
WITH SaldoProducto AS (
    SELECT pm.id_producto,
           SUM(CASE WHEN cm.naturaleza = 'CREDITO' THEN pm.monto ELSE -pm.monto END) AS saldo
    FROM Producto_Movimiento AS pm
    INNER JOIN Concepto_Movimiento AS cm ON cm.id_concepto = pm.id_concepto
    GROUP BY pm.id_producto
)
SELECT lc.id_producto, c.id_cliente, pe.nombre + ' ' + pe.apellido AS titular,
       tl.nombre AS tipo_linea, lc.limite_credito,
       -ISNULL(sp.saldo, 0) AS deuda_actual,
       lc.limite_credito + ISNULL(sp.saldo, 0) AS disponible,
       CAST(100.0 * -ISNULL(sp.saldo, 0) / NULLIF(lc.limite_credito, 0) AS DECIMAL(5,2)) AS porcentaje_uso
FROM Linea_Credito AS lc
INNER JOIN Tipo_Linea_Credito AS tl ON tl.cod_tipo_linea_credito = lc.cod_tipo_linea_credito
INNER JOIN Producto_Interviniente AS pi ON pi.id_producto = lc.id_producto AND pi.rol = 'TITULAR'
INNER JOIN Cliente AS c ON c.id_cliente = pi.id_cliente
INNER JOIN Persona AS pe ON pe.id_persona = c.id_persona
LEFT JOIN SaldoProducto AS sp ON sp.id_producto = lc.id_producto
WHERE -ISNULL(sp.saldo, 0) > 0
  AND (? = 1 OR c.id_cliente = ?)
ORDER BY porcentaje_uso DESC;
"""),
("Q8 - Movimientos de cuentas y saldo acumulado", """
SELECT cu.iban,
       ROW_NUMBER() OVER (PARTITION BY cu.id_producto ORDER BY pm.fecha_efectiva, pm.id_movimiento) AS n_mov,
       pm.fecha_efectiva, cm.nombre AS concepto, cm.naturaleza,
       pm.monto, p.cod_moneda AS moneda,
       SUM(CASE WHEN cm.naturaleza = 'CREDITO' THEN pm.monto ELSE -pm.monto END)
       OVER (PARTITION BY cu.id_producto
             ORDER BY pm.fecha_efectiva, pm.id_movimiento
             ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS saldo_acumulado
FROM Cuenta AS cu
INNER JOIN Producto AS p ON p.id_producto = cu.id_producto
INNER JOIN Producto_Movimiento AS pm ON pm.id_producto = cu.id_producto
INNER JOIN Concepto_Movimiento AS cm ON cm.id_concepto = pm.id_concepto
ORDER BY cu.id_producto, n_mov;
""")
]


def mostrar_menu():
    print("\n" + "=" * 70)
    print("SISTEMA BANCARIO".center(70))
    print("=" * 70)
    for numero, (titulo, _) in enumerate(CONSULTAS, start=1):
        print(f"{numero}. {titulo}")
    print("9. Salir")
    print("=" * 70)


def ejecutar(opcion):
    titulo, sql = CONSULTAS[int(opcion) - 1]
    print("\n" + "=" * 88 + "\n" + titulo + "\n" + "=" * 88)
    parametros = pass_param(opcion)  # primero se piden y validan los datos

    print("Conectando a la base de datos...")
    cn = obtener_conexion()
    try:
        cur = cn.cursor()
        cur.execute(sql, parametros)
        imprimir(cur)
    finally:
        cn.close()


def main():
    print(f"DB_SERVER: {os.getenv('DB_SERVER', 'sql1001.site4now.net')}")
    print(f"DB_DATABASE: {os.getenv('DB_DATABASE', '(sin configurar)')}")
    print(f"DB_AUTH: {os.getenv('DB_AUTH', 'sql')}")

    opciones = [str(i) for i in range(1, len(CONSULTAS) + 1)]
    while True:
        mostrar_menu()
        opcion = input("\nSeleccione una opción: ").strip()

        if opcion == "9":
            break
        if opcion not in opciones:
            print("\nOpción no válida. Intente otra vez.")
            continue

        # Un error muestra el mensaje y regresa al menú sin cerrar el programa
        try:
            ejecutar(opcion)
        except ValueError as e:
            print(f"\nERROR: {e}")
        except RuntimeError as e:
            print(f"\nERROR de configuración: {e}")
        except pyodbc.Error as e:
            print(f"\nERROR de SQL Server: {e}")

        input("\nPresione Enter para volver al menú...")

    print("\nSaliendo del sistema...")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nPrograma interrumpido.")
