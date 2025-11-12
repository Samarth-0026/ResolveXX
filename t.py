from threading import Lock
mutex = Lock()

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






