REQUESTS = """SELECT q.*,u.name AS student,r.name AS route,s.name AS boarding,
 old.name AS original_route,f.capacity-f.occupied AS available,
 CASE WHEN p.request_id IS NOT NULL THEN 'Verified' WHEN q.kind IN ('Cancellation','Route change') AND q.required_fee=0 THEN 'Not required' ELSE 'Unverified' END AS payment,
 p.receipt,p.amount,p.verified_at FROM requests q JOIN users u ON u.id=q.student_id
 JOIN routes r ON r.id=q.route_id JOIN boarding_points s ON s.id=q.point_id
 LEFT JOIN routes old ON old.id=q.original_route_id JOIN fleet f ON f.id=r.id LEFT JOIN payments p ON p.request_id=q.id"""
PASSES = """SELECT p.*,u.name AS student,u.roll,u.department,u.academic_year,r.name AS route,s.name AS boarding,
 s.pickup,b.identifier AS bus,CASE WHEN p.cancelled THEN 'Cancelled' WHEN p.expires<CURRENT_DATE THEN 'Expired' ELSE 'Active' END AS state,
 IF(pay.request_id IS NULL,'Unverified','Verified') AS payment FROM passes p JOIN users u ON u.id=p.student_id
 JOIN routes r ON r.id=p.route_id JOIN boarding_points s ON s.id=p.point_id LEFT JOIN buses b ON b.id=r.bus_id
 JOIN requests q ON q.pass_id=p.id AND q.kind='Application' LEFT JOIN payments pay ON pay.request_id=q.id"""
REPORTS = {
    "Route occupancy": "SELECT name AS route,identifier AS bus,capacity,occupied,capacity-occupied AS available,ROUND(100*occupied/capacity,1) AS percent_used FROM fleet",
    "Route demand": "SELECT r.name AS route,COUNT(q.id) AS applications FROM routes r LEFT JOIN requests q ON q.route_id=r.id AND q.kind='Application' GROUP BY r.id,r.name",
    "Passenger allocations": "SELECT student,roll,route,boarding,expires,state FROM ("
    + PASSES
    + ") a",
    "Pending applications": "SELECT student,route,boarding,status,submitted FROM ("
    + REQUESTS
    + ") a WHERE kind='Application' AND status IN ('Awaiting payment','Awaiting approval')",
    "Payment status": "SELECT id AS request_id,student,route,required_fee,payment,amount,receipt,verified_at FROM ("
    + REQUESTS
    + ") a",
    "Expiring passes": "SELECT student,roll,route,expires FROM ("
    + PASSES
    + ") a WHERE state='Active' AND expires<=DATE_ADD(CURRENT_DATE,INTERVAL 30 DAY)",
    "Renewals": "SELECT student,route,submitted,status,payment FROM ("
    + REQUESTS
    + ") a WHERE kind='Renewal'",
}
