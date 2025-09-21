from flask import Flask, jsonify, request
from flask_mysqldb import MySQL
from flask_cors import CORS

app = Flask(__name__)

# This is the crucial part that allows the frontend to communicate with the backend.
CORS(app)

# --- MySQL Database Configuration ---
# IMPORTANT: Make sure these details match your local MySQL setup.
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''  # Enter your MySQL root password here if you have one.
app.config['MYSQL_DB'] = 'gympro_db'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor' 

mysql = MySQL(app)

# --- USER AUTHENTICATION ROUTES ---

@app.route("/register", methods=["POST"])
def register_user():
    """Registers a new user and creates their default membership in a single transaction."""
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    cursor = mysql.connection.cursor()
    try:
        # Note: For a real-world application, ALWAYS hash passwords. This is simplified for the lab.
        cursor.execute("INSERT INTO users (email, password) VALUES (%s, %s)", (email, password))
        user_id = cursor.lastrowid
        
        # Automatically create a default membership for the new user.
        cursor.execute(
            "INSERT INTO memberships (user_id, plan, status, start_date) VALUES (%s, %s, %s, CURDATE())",
            (user_id, 'Free Tier', 'Active')
        )
        
        mysql.connection.commit()
        return jsonify({"message": "User registered successfully", "user_id": user_id}), 201
    except Exception as e:
        mysql.connection.rollback()
        if 'Duplicate entry' in str(e) and 'for key \'users.email\'' in str(e):
             return jsonify({"error": "An account with this email already exists."}), 409
        return jsonify({"error": "A database error occurred: " + str(e)}), 500
    finally:
        cursor.close()

@app.route("/login", methods=["POST"])
def login_user():
    """Logs in an existing user by verifying their credentials."""
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT user_id, email, password FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if user and user['password'] == password:
            return jsonify({"message": "Login successful", "user_id": user['user_id'], "email": user['email']}), 200
        else:
            return jsonify({"error": "Invalid email or password"}), 401
    except Exception as e:
        return jsonify({"error": "A database error occurred: " + str(e)}), 500
    finally:
        cursor.close()

# --- WORKOUT PLAN & EXERCISE ROUTES ---

@app.route("/users/<int:user_id>/plans", methods=["POST", "GET"])
def handle_workout_plans(user_id):
    """Handles creation and retrieval of workout plans for a user."""
    cursor = mysql.connection.cursor()
    try:
        if request.method == "POST":
            data = request.get_json()
            name = data.get('name')
            description = data.get('description')
            exercises = data.get('exercises', [])
            
            cursor.execute("INSERT INTO workout_plans (user_id, name, description) VALUES (%s, %s, %s)", (user_id, name, description))
            plan_id = cursor.lastrowid

            if exercises:
                exercise_data = [(plan_id, ex.get('name'), ex.get('sets'), ex.get('reps')) for ex in exercises if ex.get('name')]
                if exercise_data:
                    cursor.executemany("INSERT INTO exercises (plan_id, name, sets, reps) VALUES (%s, %s, %s, %s)", exercise_data)
            
            mysql.connection.commit()
            return jsonify({"message": "Workout plan added successfully", "plan_id": plan_id}), 201
        
        else: # GET Request
            cursor.execute("SELECT * FROM workout_plans WHERE user_id = %s ORDER BY created_at DESC", (user_id,))
            plans = cursor.fetchall()
            for plan in plans:
                cursor.execute("SELECT * FROM exercises WHERE plan_id = %s", (plan['plan_id'],))
                plan['exercises'] = cursor.fetchall()
            return jsonify(plans), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": "A database error occurred: " + str(e)}), 500
    finally:
        cursor.close()

@app.route("/plans/<int:plan_id>", methods=["DELETE"])
def delete_workout_plan(plan_id):
    """Deletes a specific workout plan and its associated exercises (due to CASCADE)."""
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("DELETE FROM workout_plans WHERE plan_id = %s", (plan_id,))
        mysql.connection.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": "Plan not found"}), 404
        return jsonify({"message": "Plan deleted successfully"}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": "A database error occurred: " + str(e)}), 500
    finally:
        cursor.close()

# --- MEMBERSHIP & WORKOUT LOG ROUTES ---

@app.route("/users/<int:user_id>/membership", methods=["GET"])
def get_user_membership(user_id):
    """Retrieves a user's membership details."""
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT plan, status, DATE_FORMAT(start_date, '%%M %%d, %%Y') as start_date FROM memberships WHERE user_id = %s", (user_id,))
        membership = cursor.fetchone()
        if not membership:
            return jsonify({"error": "Membership not found"}), 404
        return jsonify(membership), 200
    except Exception as e:
        return jsonify({"error": "A database error occurred: " + str(e)}), 500
    finally:
        cursor.close()

@app.route("/users/<int:user_id>/logs", methods=["POST", "GET"])
def handle_workout_logs(user_id):
    """Handles creation and retrieval of workout logs."""
    cursor = mysql.connection.cursor()
    try:
        if request.method == "POST":
            data = request.get_json()
            plan_id = data.get('planId')
            plan_name = data.get('planName')
            cursor.execute("INSERT INTO workout_logs (user_id, plan_id, plan_name, date) VALUES (%s, %s, %s, CURDATE())", (user_id, plan_id, plan_name))
            mysql.connection.commit()
            return jsonify({"message": "Workout logged successfully"}), 201

        else: # GET Request
            cursor.execute("SELECT log_id, plan_name, DATE_FORMAT(date, '%%W, %%M %%e, %%Y') as formatted_date FROM workout_logs WHERE user_id = %s ORDER BY date DESC LIMIT 50", (user_id,))
            logs = cursor.fetchall()
            return jsonify(logs), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": "A database error occurred: " + str(e)}), 500
    finally:
        cursor.close()

if __name__ == '__main__':
    # Runs the server on localhost, port 5000
    app.run(host='0.0.0.0', port=5000, debug=True)

