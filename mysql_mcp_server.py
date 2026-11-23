"""
MySQL MCP Server for HiRise Automation Project
Provides database tools to inspect and query the local MySQL database (hirise_automation).
"""

import os
import mysql.connector
from mcp.server.mcpserver import MCPServer

server = MCPServer(
    name="hirise-mysql-server",
    description="MCP Server for local MySQL database (hirise_automation)"
)

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
    "database": os.getenv("MYSQL_DATABASE", "hirise_automation"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
}

def get_connection():
    return mysql.connector.connect(**DB_CONFIG)

@server.tool()
def list_tables() -> list[str]:
    """List all table names present in the hirise_automation database."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SHOW TABLES")
    tables = [row[0] for row in cursor.fetchall()]
    cursor.close()
    conn.close()
    return tables

@server.tool()
def describe_table(table_name: str) -> list[dict]:
    """
    Get the schema definition (column name, type, nullability, key, default) of a specific table.
    
    :param table_name: Name of the table (e.g. 'vehiclestock', 'userrights', 'users')
    """
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(f"DESCRIBE `{table_name}`")
    schema = cursor.fetchall()
    cursor.close()
    conn.close()
    return schema

@server.tool()
def read_query(sql_query: str) -> list[dict]:
    """
    Execute a read-only SQL query (SELECT, SHOW, EXPLAIN) and return rows as dictionaries.
    
    :param sql_query: The SQL query to execute. Must be read-only.
    """
    stripped = sql_query.strip().upper()
    if not (stripped.startswith("SELECT") or stripped.startswith("SHOW") or stripped.startswith("EXPLAIN") or stripped.startswith("DESCRIBE")):
        raise ValueError("Only read-only queries (SELECT, SHOW, EXPLAIN, DESCRIBE) are allowed in read_query. Use execute_query for data modifications.")
    
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(sql_query)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

@server.tool()
def execute_query(sql_statement: str) -> dict:
    """
    Execute an INSERT, UPDATE, or DELETE query and commit the change to the database.
    
    :param sql_statement: The SQL statement to execute.
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(sql_statement)
    conn.commit()
    affected = cursor.rowcount
    last_id = cursor.lastrowid
    cursor.close()
    conn.close()
    return {
        "status": "success",
        "affected_rows": affected,
        "last_insert_id": last_id
    }

@server.tool()
def get_table_sample(table_name: str, limit: int = 5) -> list[dict]:
    """
    Retrieve sample rows from a table.
    
    :param table_name: Name of the table to sample.
    :param limit: Number of rows to return (default: 5, max: 50).
    """
    limit = min(max(1, limit), 50)
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(f"SELECT * FROM `{table_name}` LIMIT {limit}")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

if __name__ == "__main__":
    server.run(transport="stdio")
