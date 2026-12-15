CREATE TABLE IF NOT EXISTS operations_lock (id INT PRIMARY KEY) ENGINE=InnoDB;
INSERT IGNORE INTO operations_lock VALUES (1);
CREATE TABLE IF NOT EXISTS users (
 id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(100) NOT NULL, email VARCHAR(254) UNIQUE NOT NULL,
 password_hash VARCHAR(255) NOT NULL, role ENUM('Student','Administrator') NOT NULL,
 roll VARCHAR(40) UNIQUE, department VARCHAR(80), academic_year TINYINT CHECK(academic_year BETWEEN 1 AND 6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS login_limits (client CHAR(64) PRIMARY KEY, attempts INT NOT NULL, started DATETIME NOT NULL) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS buses (
 id INT AUTO_INCREMENT PRIMARY KEY, identifier VARCHAR(60) UNIQUE NOT NULL, capacity INT NOT NULL CHECK(capacity>0), enabled BOOLEAN DEFAULT TRUE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS routes (
 id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(100) UNIQUE NOT NULL, description VARCHAR(255) NOT NULL,
 arrival TIME NOT NULL, bus_id INT UNIQUE, fee DECIMAL(10,2) CHECK(fee>=0), enabled BOOLEAN DEFAULT TRUE,
 source_number INT UNIQUE, FOREIGN KEY(bus_id) REFERENCES buses(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS boarding_points (
 id INT AUTO_INCREMENT PRIMARY KEY, route_id INT NOT NULL, name VARCHAR(120) NOT NULL, seq INT NOT NULL CHECK(seq>0), pickup TIME NOT NULL,
 UNIQUE(route_id,seq), UNIQUE(route_id,id), FOREIGN KEY(route_id) REFERENCES routes(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS passes (
 id INT AUTO_INCREMENT PRIMARY KEY, student_id INT NOT NULL, route_id INT NOT NULL, point_id INT NOT NULL,
 issued DATE NOT NULL, valid_from DATE NOT NULL, expires DATE NOT NULL, cancelled BOOLEAN DEFAULT FALSE,
 FOREIGN KEY(student_id) REFERENCES users(id), FOREIGN KEY(route_id,point_id) REFERENCES boarding_points(route_id,id),
 INDEX(route_id,cancelled,expires), INDEX(student_id,expires)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS requests (
 id INT AUTO_INCREMENT PRIMARY KEY, student_id INT NOT NULL, pass_id INT, kind ENUM('Application','Renewal','Cancellation','Route change') NOT NULL,
 route_id INT NOT NULL, point_id INT NOT NULL, original_route_id INT, required_fee DECIMAL(10,2) NOT NULL CHECK(required_fee>=0),
 status ENUM('Awaiting payment','Awaiting approval','Approved','Rejected','Withdrawn') NOT NULL,
 submitted DATETIME DEFAULT CURRENT_TIMESTAMP, decision VARCHAR(255), decided_by INT, decided_at DATETIME,
 FOREIGN KEY(student_id) REFERENCES users(id), FOREIGN KEY(pass_id) REFERENCES passes(id),
 FOREIGN KEY(route_id,point_id) REFERENCES boarding_points(route_id,id), FOREIGN KEY(original_route_id) REFERENCES routes(id),
 FOREIGN KEY(decided_by) REFERENCES users(id), INDEX(student_id,status)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS payments (
 request_id INT PRIMARY KEY, amount DECIMAL(10,2) NOT NULL, receipt VARCHAR(100) UNIQUE NOT NULL, verifier INT NOT NULL, verified_at DATETIME DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(request_id) REFERENCES requests(id), FOREIGN KEY(verifier) REFERENCES users(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS payment_submissions (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, request_id INT NOT NULL, reference VARCHAR(100) UNIQUE NOT NULL,
 amount DECIMAL(10,2) NOT NULL, status ENUM('Pending','Verified','Rejected') NOT NULL DEFAULT 'Pending',
 submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, reviewed_at DATETIME, reviewed_by INT,
 INDEX(request_id,id), FOREIGN KEY(request_id) REFERENCES requests(id), FOREIGN KEY(reviewed_by) REFERENCES users(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS reference_stops (stop_id VARCHAR(64) PRIMARY KEY,name VARCHAR(200) NOT NULL,latitude DECIMAL(10,7),longitude DECIMAL(10,7)) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS audit_logs (id BIGINT AUTO_INCREMENT PRIMARY KEY, actor INT NOT NULL, action VARCHAR(80) NOT NULL, record_id INT, created DATETIME DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(actor) REFERENCES users(id)) ENGINE=InnoDB;
CREATE OR REPLACE VIEW fleet AS
 SELECT r.*, b.identifier,b.capacity,b.enabled AS bus_enabled,
 (SELECT COUNT(*) FROM passes p WHERE p.route_id=r.id AND NOT p.cancelled AND CURRENT_DATE BETWEEN p.valid_from AND p.expires) AS occupied,
 (SELECT COUNT(*) FROM boarding_points s WHERE s.route_id=r.id) AS points,
 (SELECT pickup FROM boarding_points s WHERE s.route_id=r.id ORDER BY seq LIMIT 1) AS first_pickup
 FROM routes r LEFT JOIN buses b ON b.id=r.bus_id;
