REQUESTS = """SELECT q.*,u.name AS student,r.name AS route,s.name AS boarding,
 old.name AS original_route,f.capacity-f.occupied AS available,
 CASE WHEN p.request_id IS NOT NULL THEN 'Verified' WHEN q.required_fee=0 THEN 'Not required' WHEN sub.status='Pending' THEN 'Reference submitted' WHEN sub.status='Rejected' THEN 'Reference rejected' ELSE 'Not submitted' END AS payment,
 sub.reference AS submitted_reference,sub.submitted_at,sub.status AS submission_status,p.receipt,p.amount,p.verified_at FROM requests q JOIN users u ON u.id=q.student_id
 JOIN routes r ON r.id=q.route_id JOIN boarding_points s ON s.id=q.point_id
 LEFT JOIN routes old ON old.id=q.original_route_id JOIN fleet f ON f.id=r.id LEFT JOIN payments p ON p.request_id=q.id LEFT JOIN payment_submissions sub ON sub.id=(SELECT MAX(h.id) FROM payment_submissions h WHERE h.request_id=q.id)"""
PASSES = """SELECT p.*,u.name AS student,u.roll,u.department,u.academic_year,r.name AS route,s.name AS boarding,
 s.pickup,b.identifier AS bus,CASE WHEN p.cancelled THEN 'Cancelled' WHEN p.expires<CURRENT_DATE THEN 'Expired' ELSE 'Active' END AS state,
 CASE WHEN pay.request_id IS NOT NULL THEN 'Verified' WHEN q.required_fee=0 THEN 'Not required' ELSE 'Unverified' END AS payment FROM passes p JOIN users u ON u.id=p.student_id
 JOIN routes r ON r.id=p.route_id JOIN boarding_points s ON s.id=p.point_id LEFT JOIN buses b ON b.id=r.bus_id
 JOIN requests q ON q.pass_id=p.id AND q.kind='Application' LEFT JOIN payments pay ON pay.request_id=q.id"""
REPORTS = {
    "Route occupancy": "SELECT name AS route,identifier AS bus,capacity,occupied,capacity-occupied AS available,ROUND(100*occupied/capacity,1) AS percent_used FROM fleet",
    "Route demand": """SELECT f.name AS route,
        COALESCE(d.students,0) AS current_demand,
        COALESCE(d.requests,0) AS pending_requests,
        f.occupied AS active_passengers,
        IF(f.enabled AND f.bus_enabled,f.capacity,0) AS operating_capacity,
        IF(f.enabled AND f.bus_enabled,f.capacity-f.occupied,0) AS available_seats,
        IF(f.enabled AND f.bus_enabled,ROUND(100*f.occupied/f.capacity,1),NULL) AS percent_used,
        CASE WHEN NOT (f.enabled AND COALESCE(f.bus_enabled,0)) THEN 'Out of service'
             WHEN f.occupied>=f.capacity THEN 'Full'
             WHEN 100*f.occupied >= %s*f.capacity THEN 'Near capacity'
             ELSE 'Available' END AS capacity_state
        FROM fleet f LEFT JOIN (
            SELECT route_id,COUNT(DISTINCT student_id) AS students,COUNT(*) AS requests
            FROM requests WHERE kind IN ('Application','Route change')
            AND status IN ('Awaiting payment','Awaiting approval') GROUP BY route_id
        ) d ON d.route_id=f.id ORDER BY f.name""",
    "Passenger allocations": "SELECT student,roll,route,boarding,expires,state FROM ("
    + PASSES
    + ") a",
    "Pending applications": "SELECT student,route,boarding,status,submitted FROM ("
    + REQUESTS
    + ") a WHERE kind='Application' AND status IN ('Awaiting payment','Awaiting approval')",
    "Payment status": "SELECT id AS request_id,student,route,required_fee,submitted_reference,submitted_at,submission_status,payment,status AS request_status,amount,receipt,verified_at FROM ("
    + REQUESTS
    + ") a",
    "Expiring passes": "SELECT student,roll,route,expires FROM ("
    + PASSES
    + ") a WHERE state='Active' AND expires<=DATE_ADD(CURRENT_DATE,INTERVAL 30 DAY)",
    "Renewals": """SELECT p.id AS pass_id,u.name AS student,u.roll,r.name AS route,p.expires,
        DATEDIFF(p.expires,CURRENT_DATE) AS days_to_expiry,
        CASE WHEN p.cancelled THEN 'Cancelled' WHEN p.expires<CURRENT_DATE THEN 'Expired'
             WHEN p.valid_from>CURRENT_DATE THEN 'Upcoming'
             WHEN p.expires<=DATE_ADD(CURRENT_DATE,INTERVAL 30 DAY) THEN 'Expiring'
             ELSE 'Active' END AS pass_state,
        CAST(q.id AS CHAR) AS renewal_request,q.submitted,q.status AS renewal_status, q.payment
        FROM passes p JOIN users u ON u.id=p.student_id JOIN routes r ON r.id=p.route_id
        LEFT JOIN (""" + REQUESTS + """) q ON q.id=(
            SELECT MAX(h.id) FROM requests h WHERE h.kind='Renewal' AND h.pass_id=p.id
        ) ORDER BY p.cancelled,p.expires,p.id""",
}
