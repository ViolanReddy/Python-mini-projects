import os
import sqlite3
import math
from flask import (
    Flask, 
    render_template, 
    request, 
    redirect,
    url_for,
    flash 
)

app = Flask(__name__)

app.secret_key = "dhl-development-secret-key"

# Database configuration
DATABASE = os.path.join(app.instance_path, "dhl.db")

# DHL PRICING CONFIGURATION

PRICE_PER_KG = 20.00

PRICE_PER_KM = 2.00

INITIAL_DISCOUNT = 5.0

DISCOUNT_INCREMENT = 1.5

DISCOUNT_DISTANCE_INTERVAL = 50

MAX_DELIVERY_DISTANCE = 1000

# DATABASE CONNECTION
def get_db():
    connection = sqlite3.connect(DATABASE)

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")

    return connection

# DELIVERY CHARGE CALCULATOR
def calculate_delivery_charge(weight, distance):
    # Validate input
    if not math.isfinite(weight) or not math.isfinite(distance):
        raise ValueError("Weight and distance must be valid numbers.")

    if weight <= 0:
        raise ValueError("Parcel weight must be greater than zero.")

    if distance <= 0:
        raise ValueError("Delivery distance must be greater than zero.")

    if distance > MAX_DELIVERY_DISTANCE:
        raise ValueError("Maximum delivery distance is 1000 Km.")

    # Step 1: Calculate package price
    package_price = weight * PRICE_PER_KG

    # Step 2: Calculate distance charge
    distance_charge = distance * PRICE_PER_KG

    # Step 3: Determine discount eligibility
    discount_percentage = 0.0

    if weight < 50 and distance > 100:
        additional_distance = distance - 100

        completed_intervals = (
            additional_distance // DISCOUNT_DISTANCE_INTERVAL
        )

        discount_percentage = (
            INITIAL_DISCOUNT + completed_intervals * DISCOUNT_INCREMENT
        )

    # Step 4: Calculate discount amount
    discount_amount = (
        package_price * discount_percentage / 100
    )

    # Step 5: Calculate final delivery charge
    total_charge = (
        package_price + distance_charge - discount_amount
    )

    # Return calculated amounts
    return {
        "package_price": round(package_price, 2),
        "distance_charge": round(distance_charge, 2),
        "discount_percentage": round(discount_percentage, 2),
        "discount_amount": round(discount_amount, 2),
        "total_charge": round(total_charge, 2)
    }
# CREATE DATABASE TABLES
def init_db():
    os.makedirs(app.instance_path, exist_ok=True)

    connection = get_db()

    connection.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT,
            address TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS parcels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            weight REAL NOT NULL,
            destination TEXT NOT NULL,
            distance REAL NOT NULL,
            package_price REAL NOT NULL DEFAULT 0,
            distance_charge REAL NOT NULL DEFAULT 0,
            discount_percentage REAL NOT NULL DEFAULT 0,
            discount_amount REAL NOT NULL DEFAULT 0,
            total_charge REAL NOT NULL DEFAULT 0,
            status TEXT DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id)
                REFERENCES customers(id)
        );

        CREATE TABLE IF NOT EXISTS drivers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            employee_number TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'Available',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS vehicles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_number TEXT UNIQUE NOT NULL,
            make TEXT NOT NULL,
            model TEXT NOT NULL,
            vehicle_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Available',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    
    # add pricing columns to existing Db without
    # deleting previously registered parcels.
    existing_columns = {
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(parcels)"
        ).fetchall()
    }

    new_columns = {
        "package_price": "REAL NOT NULL DEFAULT 0",
        "distance_charge": "REAL NOT NULL DEFAULT 0",
        "discount_percentage": "REAL NOT NULL DEFAULT 0",
        "discount_amount": "REAL NOT NULL DEFAULT 0",
        "total_charge": "REAL NOT NULL DEFAULT 0"
    }

    for column_name, column_type in new_columns.items():
        if column_name not in existing_columns:
            connection.execute(
                f"ALTER TABLE parcels ADD COLUMN "
                f"{column_name} {column_type}"
            )
           
    connection.commit()

    connection.close()

# DASHBOARD
@app.route("/")
def home():

    connection = get_db()

    total_parcels = connection.execute(
        "SELECT COUNT(*) FROM parcels"
    ).fetchone()[0]

    pending_deliveries = connection.execute(
        "SELECT COUNT(*) FROM parcels WHERE status = 'Pending'"
    ).fetchone()[0]

    completed_deliveries = connection.execute(
        "SELECT COUNT(*) FROM parcels WHERE status = 'Delivered'"
    ).fetchone()[0]

    recent_shipments = connection.execute("""
        SELECT
            parcels.id,
            customers.first_name,
            customers.last_name,
            parcels.destination,
            parcels.weight,
            parcels.status

        FROM parcels

        JOIN customers
        ON parcels.customer_id = customers.id

        ORDER BY parcels.id DESC

        LIMIT 5
    """).fetchall()

    connection.close()

    dashboard_stats = {
        "total_parcels": total_parcels,
        "pending_deliveries": pending_deliveries,
        "completed_deliveries": completed_deliveries,
        "vehicles_available": 0
    }

    return render_template(
        "index.html",
        stats=dashboard_stats,
        shipments=recent_shipments
    )

# CUSTOMER REGISTRATION
@app.route("/customers", methods=["GET", "POST"])
def customers():
    if request.method == "POST":

        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()
        address = request.form.get("address", "").strip()

        if not all([first_name, last_name, phone, address]):

            flash("Please complete all required fields.", "error")

            return redirect(url_for("customers"))

        connection = get_db()

        connection.execute("""
            INSERT INTO customers
            (first_name, last_name, phone, email, address)

            VALUES (?, ?, ?, ?, ?)
        """, (first_name, last_name, phone, email, address))

        connection.commit()

        connection.close()

        flash("Customer successfully registered!", "success")

        return redirect(url_for("customers"))

    connection = get_db()

    customer_list = connection.execute("""
        SELECT * FROM customers
        ORDER BY id DESC
    """).fetchall()

    connection.close()

    return render_template(
        "customers.html",
        customers=customer_list
    )

# PARCEL REGISTRATION
@app.route("/parcels", methods=["GET", "POST"])
def parcels():
    """STEP 6 edit this function with codex code"""
    if request.method == "POST":
        customer_id = request.form.get(
            "customer_id", ""
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        destination = request.form.get(
            "destination", ""
        ).strip()

        if not all([customer_id, description, destination]):
            flash("Please complete all required field.", "error")

            return redirect(url_for("parcels"))

        try:
            weight = float(request.form.get("weight", ""))

            distance = float(request.form.get("distance", ""))

            if not math.isfinite(weight) or not math.isfinite(distance):
                raise ValueError

            if weight <= 0 or distance <= 0:
                raise ValueError

            if distance > MAX_DELIVERY_DISTANCE:
                flash(
                    "Parcels cannot travel more than 1000Km.", "error"
                )

                return redirect(url_for(parcels))

        except (ValueError, TypeError):
            flash(
                "Please enter valid positive weight and distance values.", "error"
            )

            return redirect(url_for("parcels"))

        # Calculate delivery charges
        charges = calculate_delivery_charge(weight, distance)

        connection = get_db()

        customer = connection.execute(
            "SELECT id FROM customers WHERE id = ?",
            (customer_id)
        ).fetchone()

        if customer is None:
            connection.close()

            flash("Please select a valid customer.", "error")

            return redirect(url_for("parcels"))

        # Save parcel and calculated charges
        connection.execute("""
            INSERT INTO parcels(
                customer_id,
                description,
                weight,
                destination,
                distance,
                package_price,
                distance_charge,
                discount_percentage,
                discount_amount,
                total_charge
            )
            
            VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            customer_id,
            description,
            weight,
            destination,
            distance,
            charges["package_price"],
            charges["distance_charge"],
            charges["discount_percentage"],
            charges["discount_amount"],
            charges["total_charge"]
        ))

        connection.commit()

        connection.close()

        flash(
            f"Parcels registered successfully!"
            f"/nDelivery charge: R{charges['total_charge']:.2f}",
            "success"
        )

        return redirect(url_for("parcels"))

    # Retrieve registered customers and parcels
    connection = get_db()

    customer_list = connection.execute("""
        SELECT * FROM customers
        ORDER BY first_name
    """).fetchall()

    parcel_list = connection.execute("""
        SELECT
            parcels.*,
            customers.first_name,
            customers.last_name
        
        FROM parcels
        
        JOIN customers
        ON parcels.customer_id = customers.id
        
        ORDER BY parcels.id DESC
    """).fetchall()

    connection.close()

    return render_template(
        "parcels.html",
        customers=customer_list,
        parcels=parcel_list
    )

# Driver Registration
@app.route("/drivers", methods=["GET", "POST"])
def drivers():
    if request.method == "POST":

        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        phone = request.form.get("phone", "").strip()
        employee_number = request.form.get("employee_number", "").strip()

        if not all ([first_name, last_name, phone, employee_number]):
            flash("Please complete all fields", "error")
            return redirect(url_for("drivers"))

        connection = get_db()

        try:
            connection.execute(
                """
                INSERT INTO drivers
                (first_name, last_name, phone, employee_number)
                VALUES (?, ?, ?, ?)
                """,
                (first_name, last_name, phone, employee_number)
            )

            connection.commit()
            flash("Driver registered successfully!", "success")

        except sqlite3.IntegrityError:
            flash("This employee number is already registered.", "error")

        finally:
            connection.close()

        return redirect(url_for("drivers"))

    connection = get_db()

    driver_list = connection.execute (
        "SELECT * FROM drivers ORDER BY id DESC"
    ).fetchall()

    connection.close()

    return render_template("drivers.html", drivers=driver_list)

"""
@app.route("/")
def home():
    dashboard_stats = {
        "total_parcels": 128,
        "pending_deliveries": 24,
        "completed_deliveries": 89,
        "vehicles_available": 6
    }

    #Sample shipments
    recent_shipments = [
        {
            "waybill": "DHL10001",
            "customer": "John Smith",
            "destination": "Cape Town",
            "weight": 12,
            "status": "In Transit"
        },
        {
            "waybill": "DHL10002",
            "customer": "Sarah Johnson",
            "destination": "Johannesburg",
            "weight": 8,
            "status": "Delivered"
        },
        {
            "waybill": "DHL10003",
            "customer": "Michael Brown",
            "destination": "Pretoria",
            "weight": 25,
            "status": "Pending"
        },
        {
            "waybill": "DHL10004",
            "customer": "Emily Davis",
            "destination": "Gqeberha",
            "weight": 15,
            "status": "In Transit"
        }
    ]
    
    return render_template(
        "index.html",
        stats=dashboard_stats,
        shipments=recent_shipments
    )
"""

if __name__ == "__main__":
    init_db()
    app.run(debug=True)