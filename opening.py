import mysql.connector
from mysql.connector import Error

def connect_to_database():
    """Establishes and returns a connection to the MySQL database."""
    try:
        conn = mysql.connector.connect(
            host="localhost",        
            user="root",             
            password="----",         
            database="----"
        )

        if conn.is_connected():
            return conn

    except Error as e:
        print(f"Error while connecting to MySQL: {e}")
        return None