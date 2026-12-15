-- Back up first and apply before deploying the new application.
-- Rollback: restore the previous application and retain this additive table for audit.
CREATE TABLE IF NOT EXISTS payment_submissions (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, request_id INT NOT NULL, reference VARCHAR(100) UNIQUE NOT NULL,
 amount DECIMAL(10,2) NOT NULL, status ENUM('Pending','Verified','Rejected') NOT NULL DEFAULT 'Pending',
 submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, reviewed_at DATETIME, reviewed_by INT,
 INDEX(request_id,id), FOREIGN KEY(request_id) REFERENCES requests(id), FOREIGN KEY(reviewed_by) REFERENCES users(id)
) ENGINE=InnoDB;
