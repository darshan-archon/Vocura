-- A second, fictional hospital for testing the connector: MariaDB/MySQL, its own table names, short codes for words,
-- names as SURNAME, First, phones as people typed them, date and time in separate columns, and weekly doctor hours
-- instead of a table of times. Every person here is invented.
CREATE TABLE mst_speciality (spec_cd CHAR(4) PRIMARY KEY, spec_desc VARCHAR(80) NOT NULL, block_nm VARCHAR(20), floor_no INT);
CREATE TABLE mst_doctor (doc_no CHAR(4) PRIMARY KEY, first_nm VARCHAR(40), last_nm VARCHAR(40), spec_cd CHAR(4) NOT NULL,
  degree VARCHAR(60), cabin VARCHAR(10), sex_cd CHAR(1), active_yn CHAR(1) NOT NULL DEFAULT 'Y', FOREIGN KEY (spec_cd) REFERENCES mst_speciality(spec_cd));
CREATE TABLE opd_session (doc_no CHAR(4) NOT NULL, day_no TINYINT NOT NULL COMMENT '1 = Sunday ... 7 = Saturday', from_tm TIME NOT NULL,
  to_tm TIME NOT NULL, mins INT NOT NULL, PRIMARY KEY (doc_no, day_no, from_tm));
CREATE TABLE doctor_leave (doc_no CHAR(4) NOT NULL, from_dt DATE NOT NULL, to_dt DATE NOT NULL);
CREATE TABLE patient_master (uhid VARCHAR(12) PRIMARY KEY, pat_name VARCHAR(80) NOT NULL, mobile_no VARCHAR(20), birth_dt DATE,
  gender VARCHAR(8), lang_pref VARCHAR(10), reg_no INT NOT NULL AUTO_INCREMENT UNIQUE);
CREATE TABLE opd_appointment (appt_no INT PRIMARY KEY AUTO_INCREMENT, doc_no CHAR(4) NOT NULL, appt_dt DATE NOT NULL, appt_tm TIME NOT NULL,
  uhid VARCHAR(12) NOT NULL, stat CHAR(1) NOT NULL DEFAULT 'S' COMMENT 'S scheduled, A arrived, D done, X cancelled, N did not come',
  vtype CHAR(2) NOT NULL DEFAULT 'NW', booked_via VARCHAR(10) NOT NULL DEFAULT 'COUNTER', created_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  live TINYINT AS (IF(stat = 'X', NULL, 1)) PERSISTENT, UNIQUE KEY one_patient_per_time (doc_no, appt_dt, appt_tm, live),
  KEY by_patient (uhid), FOREIGN KEY (doc_no) REFERENCES mst_doctor(doc_no), FOREIGN KEY (uhid) REFERENCES patient_master(uhid));
CREATE TABLE opd_bill (bill_no INT PRIMARY KEY AUTO_INCREMENT, appt_no INT NOT NULL, net_amt DECIMAL(10,2) NOT NULL, paid_yn CHAR(1) NOT NULL);
CREATE TABLE lab_request (req_no INT PRIMARY KEY AUTO_INCREMENT, appt_no INT NOT NULL, test_nm VARCHAR(60) NOT NULL, ready_yn CHAR(1) NOT NULL);

INSERT INTO mst_speciality VALUES ('CARD','Cardiology','A',1),('OBGY','Obstetrics & Gynaecology','B',2),('NEUR','Neurology','A',2),
  ('DENT','Dental','C',0),('GMED','General Medicine','A',0),('ORTH','Orthopedics','B',0),('PAED','Pediatrics','B',1),('PHYS','Physiotherapy','C',0);
INSERT INTO mst_doctor VALUES ('D001','Leela','Krishnan','CARD','MD, DM (Cardiology)','A-101','F','Y'),
  ('D002','Rakesh','Bansal','CARD','MD, DM (Cardiology)','A-102','M','Y'),('D003','Shabnam','Ali','OBGY','MD (OBG)','B-201','F','Y'),
  ('D004','Joseph','Thomas','NEUR','MD, DM (Neurology)','A-204','M','Y'),('D005','Ritika','Chopra','DENT','BDS, MDS','C-01','F','Y'),
  ('D006','Sandeep','Kale','GMED','MD (Medicine)','A-05','M','Y'),('D007','Harpreet','Gill','ORTH','MS (Ortho)','B-03','M','Y'),
  ('D008','Nandini','Rao','PAED','MD (Paediatrics)','B-104','F','Y'),('D009','Tenzin','Bhutia','PHYS','MPT','C-07','F','Y'),
  ('D010','Mohan','Lal','GMED','MD (Medicine)','A-06','M','N');
