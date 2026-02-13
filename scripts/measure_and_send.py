#!/usr/bin/env python3

import datetime
import sqlite3
import logging
import argparse
import json

# Configure basic logging, will be updated later with argparse
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

try:
    # This import is required to initialize the board
    from enviroplus import gas
except ImportError:
    logging.error("The 'enviroplus-python' library is not installed. Please install it by running: pip3 install enviroplus-python")
    exit()

try:
    # The BME280 sensor for temperature, pressure, and humidity
    from bme280 import BME280
except ImportError:
    logging.error("The 'bme280' library is not installed. Please install it by running: pip3 install enviroplus-python[bme280]")
    exit()

try:
    # The LTR559 sensor for light
    from ltr559 import LTR559
except ImportError:
    logging.error("The 'ltr559' library is not installed. Please install it by running: pip3 install enviroplus-python[ltr559]")
    exit()

try:
    # The PMS5003 sensor for particulate matter
    from pms5003 import PMS5003, ReadTimeoutError, SerialTimeoutError
except ImportError:
    logging.error("The 'pms5003' library is not installed. Please install it by running: pip3 install pms5003")
    exit()

# Initialize the sensors
bme280 = BME280()
ltr559 = LTR559()
pms5003_sensor = PMS5003()


def create_database_table(db_file):
    """
    Connects to the SQLite database and creates the 'measurements' table
    if it doesn't already exist.
    """
    conn = sqlite3.connect(db_file)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS measurements (
                    timestamp DATETIME,
                    temperature REAL,
                    pressure REAL,
                    humidity REAL,
                    light_lux REAL,
                    light_proximity REAL,
                    pm1_0_standard REAL,
                    pm2_5_standard REAL,
                    pm10_standard REAL,
                    pm1_0_env REAL,
                    pm2_5_env REAL,
                    pm10_env REAL,
                    oxidising REAL,
                    reducing REAL,
                    nh3 REAL
                )""")
    conn.commit()
    conn.close()


def get_sensor_data():
    """
    Reads all available data from the Enviro+ sensors.
    Handles potential errors with PMS5003 and gas sensor readings.
    Returns a dictionary of sensor data.
    """
    data = {}

    # BME280 readings
    data["temperature"] = bme280.get_temperature()
    data["pressure"] = bme280.get_pressure()
    data["humidity"] = bme280.get_humidity()

    # LTR559 readings
    data["light_lux"] = ltr559.get_lux()
    data["light_proximity"] = ltr559.get_proximity()

    try:
        # PMS5003 particulate matter readings
        pms5003_data = pms5003_sensor.read()
        data["pm1_0_standard"] = pms5003_data.pm_ug_per_m3(1.0, False)
        data["pm2_5_standard"] = pms5003_data.pm_ug_per_m3(2.5, False)
        data["pm10_standard"] = pms5003_data.pm_ug_per_m3(10, False)
        data["pm1_0_env"] = pms5003_data.pm_ug_per_m3(1.0, True)
        data["pm2_5_env"] = pms5003_data.pm_ug_per_m3(2.5, True)
        data["pm10_env"] = pms5003_data.pm_ug_per_m3(None, True)
    except (ReadTimeoutError, SerialTimeoutError):
        # This can happen if the sensor is not ready
        logging.warning("PMS5003 sensor read timeout. Skipping particulate matter data.")
        data.update({"pm1_0_standard": None, "pm2_5_standard": None, "pm10_standard": None, "pm1_0_env": None, "pm2_5_env": None, "pm10_env": None})

    # Gas sensor readings
    gas_data = gas.read_all()
    data["oxidising"] = gas_data.oxidising
    data["reducing"] = gas_data.reducing
    data["nh3"] = gas_data.nh3

    return data


def log_data_local(data, db_file):
    """
    Inserts a single set of sensor data into the SQLite database.
    """
    conn = sqlite3.connect(db_file)
    c = conn.cursor()
    try:
        c.execute(
            "INSERT INTO measurements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                data["timestamp"],
                data["temperature"],
                data["pressure"],
                data["humidity"],
                data["light_lux"],
                data["light_proximity"],
                data["pm1_0_standard"],
                data["pm2_5_standard"],
                data["pm10_standard"],
                data["pm1_0_env"],
                data["pm2_5_env"],
                data["pm10_env"],
                data["oxidising"],
                data["reducing"],
                data["nh3"],
            ),
        )
        conn.commit()
        logging.info("Data logged successfully to local database.")
    except Exception as e:
        logging.error(f"Error logging data to local database: {e}")
    finally:
        conn.close()


def log_data_remote(data, url):
    """
    Sends a single set of sensor data to a remote URL as a POST request.
    """
    try:
        import requests

        headers = {"Content-type": "application/json", "Accept": "text/plain"}
        response = requests.post(url, data=json.dumps(data), headers=headers)
        response.raise_for_status()  # Raise an exception for bad status codes
        logging.info(f"Data logged successfully to remote URL: {url}")
    except requests.exceptions.RequestException as e:
        logging.error(f"Error logging data to remote URL: {e}")
        logging.warning("Skipping remote data logging.")


if __name__ == "__main__":
    # Mapping for log levels
    LOG_LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING, "error": logging.ERROR, "critical": logging.CRITICAL}

    parser = argparse.ArgumentParser(description="Log environmental data from an Enviro+ HAT to an SQLite database or a remote URL.")
    parser.add_argument("--db-file", type=str, default="enviroplus_data.db", help="Specify the name of the local database file.")
    parser.add_argument("--log-level", type=str, default="info", choices=list(LOG_LEVELS.keys()), help="Set the logging level (debug, info, warning, error, critical).")
    parser.add_argument("--remote-url", type=str, default=None, help="Specify a remote URL to send the data to via a POST request.")

    args = parser.parse_args()

    # Update the logging level based on the argument
    logging.getLogger().setLevel(LOG_LEVELS[args.log_level])

    logging.info("Starting Enviro+ data logger.")

    timestamp = datetime.datetime.now().isoformat()

    logging.info(f"Reading sensor data for timestamp: {timestamp}")
    sensor_data = get_sensor_data()
    sensor_data["timestamp"] = timestamp

    logging.debug(f"Sensor data read: {sensor_data}")

    if args.remote_url:
        log_data_remote(sensor_data, args.remote_url)
    else:
        create_database_table(args.db_file)
        log_data_local(sensor_data, args.db_file)

    logging.info("Exiting.")
