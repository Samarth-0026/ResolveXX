from flask import Flask, render_template, request, redirect, url_for, session, flash, json
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
from threading import Lock
import os
from sqlalchemy.exc import IntegrityError 

# --- Configuration ---
app = Flask(__name__, template_folder='templates')
app.secret_key = 'your_secret_key' 

# Database setup
basedir = os.path.abspath(os.path.dirname(__file__))
instance_path = os.path.join(basedir, 'instance')
if not os.path.exists(instance_path):
    os.makedirs(instance_path)
db_path = os.path.join(instance_path, 'resolvex.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
mutex = Lock()

# --- Models (Strictly Separate) ---
class Customer(db.Model):
    customer_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    unique_id = db.Column(db.String(50), unique=True, nullable=False)
    address = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    
    def __repr__(self):
        return f"<Customer {self.customer_id}: {self.name}>"

class Agent(db.Model):
    agent_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    
    def __repr__(self):
        return f"<Agent {self.agent_id}: {self.name}>"

class Ticket(db.Model):
    ticket_id = db.Column(db.Integer, primary_key=True)
    issue_description = db.Column(db.String(500), nullable=False)
    priority = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(20), default='Pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)
    
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.customer_id'), nullable=False)
    agent_id = db.Column(db.Integer, db.ForeignKey('agent.agent_id'))
    
    customer = db.relationship('Customer', backref='tickets')
    agent = db.relationship('Agent', backref='assigned_tickets')
    
    def __repr__(self):
        return f"<Ticket {self.ticket_id}: {self.status}>"

# --- Utility Functions (Separate Session Management) ---
def auto_detect_priority(issue_description):
    """
    Automatically detect priority based on keywords in the issue description.
    Payment and refund issues are always urgent, others are normal.
    Returns 'Urgent' or 'Normal' priority.
    """
    issue_lower = issue_description.lower()
    
    # Payment and refund related keywords - always urgent
    payment_refund_keywords = [
        'payment', 'refund', 'money', 'charge', 'charged', 'billing', 'bill',
        'invoice', 'transaction', 'credit card', 'debit card', 'bank', 'account',
        'paypal', 'payment failed', 'payment error', 'double charge', 'overcharged',
        'unauthorized charge', 'wrong amount', 'refund request', 'money back',
        'subscription', 'auto renewal', 'cancel subscription', 'financial'
    ]
    
    # Check if any payment/refund keywords are present
    for keyword in payment_refund_keywords:
        if keyword in issue_lower:
            return 'Urgent'
    
    # If no payment/refund keywords found, default to Normal
    return 'Normal'
def get_customer_session():
    # Only checks for customer_id in session
    if 'customer_id' in session:
        return Customer.query.get(session['customer_id'])
    return None

def get_agent_session():
    # Only checks for agent_id in session
    if 'agent_id' in session:
        return Agent.query.get(session['agent_id'])
    return None

# --- Main Routes ---
@app.route('/')
def home():
    return render_template('dashboard.html') 

@app.route('/logout')
def logout():
    # Clears session regardless of role
    session.clear()
    flash('You have been logged out.')
    return redirect(url_for('home'))

# ------------------- Customer Management (Only Customers) -------------------

@app.route('/customer/register', methods=['GET', 'POST'])
def customer_register():
    if request.method == 'POST':
        # Creates only a Customer record
        try:
            new_customer = Customer(
                name=request.form['name'],
                unique_id=request.form['unique_id'],
                address=request.form['address'],
                phone=request.form['phone'],
                email=request.form['email'],
                password=request.form['password'] 
            )
            db.session.add(new_customer)
            db.session.commit()
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('customer_login'))
        
        except IntegrityError:
            db.session.rollback() 
            flash('Error: This email or Unique ID is already registered. Please try a different one.', 'danger')
            return redirect(url_for('customer_register'))
            
    return render_template('customer/register.html')

@app.route('/customer/login', methods=['GET', 'POST'])
def customer_login():
    if request.method == 'POST':
        # Queries only the Customer table
        customer = Customer.query.filter_by(email=request.form['email']).first()
        if customer and customer.password == request.form['password']:
            session['customer_id'] = customer.customer_id # Sets customer session key
            flash('Login successful!')
            return redirect(url_for('customer_dashboard'))
        flash('Invalid email or password.', 'danger')
    return render_template('customer/login.html')

@app.route('/customer/dashboard')
def customer_dashboard():
    customer = get_customer_session()
    if not customer:
        return redirect(url_for('customer_login'))
    
    tickets = Ticket.query.filter_by(customer_id=customer.customer_id).order_by(Ticket.created_at.desc()).all()
    return render_template('customer/dashboard.html', customer=customer, tickets=tickets)

@app.route('/customer/new_ticket', methods=['GET', 'POST'])
def new_ticket():
    customer = get_customer_session()
    if not customer:
        return redirect(url_for('customer_login'))

    if request.method == 'POST':
        issue_description = request.form['issue_description']
        auto_priority = auto_detect_priority(issue_description)
        
        new_ticket = Ticket(
            customer_id=customer.customer_id,
            issue_description=issue_description,
            priority=auto_priority,
            status='Pending'
        )
        db.session.add(new_ticket)
        db.session.commit()
        flash(f'Ticket {new_ticket.ticket_id} created successfully! Priority automatically set to: {auto_priority}', 'success')
        
        return render_template('customer/confirmation.html')
    
    return render_template('customer/new_ticket.html')

# ------------------- Agent Management (Only Agents) -------------------

@app.route('/agent/register', methods=['GET', 'POST'])
def agent_register():
    if request.method == 'POST':
        # Creates only an Agent record
        try:
            new_agent = Agent(
                name=request.form['name'],
                email=request.form['email'],
                password=request.form['password']
            )
            db.session.add(new_agent)
            db.session.commit()
            flash('Agent registration successful! Please log in.', 'success')
            return redirect(url_for('agent_login'))
        except IntegrityError:
            db.session.rollback() 
            flash('Error: This email is already registered for an agent.', 'danger')
            return redirect(url_for('agent_register'))
            
    return render_template('agent/register.html')

@app.route('/agent/login', methods=['GET', 'POST'])
def agent_login():
    if request.method == 'POST':
        # Queries only the Agent table
        agent = Agent.query.filter_by(email=request.form['email']).first()
        if agent and agent.password == request.form['password']:
            session['agent_id'] = agent.agent_id # Sets agent session key
            if agent.is_admin:
                return redirect(url_for('admin_dashboard'))
            
            flash('Login successful!')
            return redirect(url_for('agent_dashboard'))
        flash('Invalid email or password.', 'danger')
    return render_template('agent/login.html')

@app.route('/agent/dashboard')
def agent_dashboard():
    agent = get_agent_session()
    if not agent:
        return redirect(url_for('agent_login'))
    
    tickets = Ticket.query.filter_by(status='Pending').order_by(
        Ticket.priority.desc(), Ticket.created_at.asc()
    ).all()
    
    customers = Customer.query.all()
    
    return render_template('agent/dashboard.html', agent=agent, tickets=tickets, customers=customers)

@app.route('/agent/pick_ticket', methods=['POST'])
def pick_ticket():
    agent = get_agent_session()
    if not agent:
        return redirect(url_for('agent_login'))
    
    with mutex:
        ticket = Ticket.query.filter_by(status='Pending').order_by(
            Ticket.priority.desc(), Ticket.created_at.asc()
        ).first()
        
        if ticket:
            ticket.status = 'In-progress'
            ticket.agent_id = agent.agent_id
            db.session.commit()
            flash(f'Ticket {ticket.ticket_id} picked successfully!', 'success')
            return redirect(url_for('ticket_detail', ticket_id=ticket.ticket_id))
        else:
            flash('No pending tickets available right now.', 'info')
            return redirect(url_for('agent_dashboard'))

@app.route('/agent/ticket/<int:ticket_id>')
def ticket_detail(ticket_id):
    if 'agent_id' not in session:
        return redirect(url_for('agent_login'))
    
    ticket = Ticket.query.get_or_404(ticket_id)
    customer = ticket.customer
    
    return render_template('agent/ticket_detail.html', ticket=ticket, customer=customer)

@app.route('/agent/resolve_ticket/<int:ticket_id>', methods=['POST'])
def resolve_ticket(ticket_id):
    if 'agent_id' not in session:
        return redirect(url_for('agent_login'))
    
    ticket = Ticket.query.get_or_404(ticket_id)
    ticket.status = 'Resolved'
    ticket.resolved_at = datetime.utcnow()
    db.session.commit()
    flash('Ticket resolved!', 'success')
    
    return redirect(url_for('agent_dashboard'))

# ------------------- Admin Dashboard -------------------
@app.route('/admin/dashboard')
def admin_dashboard():
    agent = get_agent_session()
    if not agent or not agent.is_admin:
        flash('Unauthorized access. Admin privileges required.', 'danger')
        return redirect(url_for('home'))

    tickets = Ticket.query.all()
    customers = Customer.query.all()
    agents = Agent.query.all()
    
    # --- Analytics Calculations ---
    total_resolution_seconds = 0
    agent_workload = {agent.agent_id: {'name': agent.name, 'resolved_count': 0, 'in_progress_count': 0} for agent in agents}
    resolved_tickets_count = 0

    for ticket in tickets:
        if ticket.status == 'Resolved' and ticket.resolved_at and ticket.created_at:
            time_diff = ticket.resolved_at - ticket.created_at
            total_resolution_seconds += time_diff.total_seconds()
            resolved_tickets_count += 1
            if ticket.agent_id in agent_workload:
                agent_workload[ticket.agent_id]['resolved_count'] += 1
        
        if ticket.status == 'In-progress' and ticket.agent_id in agent_workload:
            agent_workload[ticket.agent_id]['in_progress_count'] += 1

    if resolved_tickets_count > 0:
        avg_seconds = total_resolution_seconds / resolved_tickets_count
        hours, remainder = divmod(avg_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        average_resolution_time = f"{int(hours):02}:{int(minutes):02}:{int(seconds):02}"
    else:
        average_resolution_time = "N/A (No tickets resolved)"
    
    return render_template(
        'admin/dashboard.html', 
        tickets=tickets, 
        customers=customers, 
        agents=agents,
        average_resolution_time=average_resolution_time,
        total_resolved_tickets=resolved_tickets_count,
        agent_workload=agent_workload
    )


if __name__ == '__main__':
    with app.app_context():
        db.create_all() 
        
        # --- Default Admin Creation ---
        if Agent.query.filter_by(email='admin@resolvex.com').first() is None:
            default_admin = Agent(
                name='Admin ResolveX',
                email='admin@resolvex.com',
                password='admin',  
                is_admin=True     
            )
            db.session.add(default_admin)
            db.session.commit()
            print("Default Admin created: admin@resolvex.com / admin")
        # ---------------------------
        
    host = os.environ.get('FLASK_RUN_HOST', '127.0.0.1')
    port = int(os.environ.get('FLASK_RUN_PORT', os.environ.get('PORT', 5000)))
    debug = os.environ.get('FLASK_DEBUG', 'True').lower() in ('1', 'true', 'yes')
    app.run(host=host, port=port, debug=debug)