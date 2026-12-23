  use patent_project;
  CREATE TABLE `patent_claims` (
  `C_no` int NOT NULL AUTO_INCREMENT,
  `Claims` text,
  `Patent_Id` varchar(20) DEFAULT NULL,
  PRIMARY KEY (`C_no`),
  KEY `Patent_Id` (`Patent_Id`),
  CONSTRAINT `patent_claims_ibfk_1` FOREIGN KEY (`Patent_Id`) REFERENCES `patent_intro` (`Patent_Id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

select * from patent_intro;
SELECT * FROM patent_classifications;
SELECT * FROM patent_assignee;
SELECT * FROM patent_claims;
SELECT * FROM patent_images;
SELECT * FROM patent_inventor;
SELECT * FROM patent_description;

-- truncating all the tables.
-- truncate patent_intro;
-- truncate patent_classifications;
-- truncate patent_assignee;
-- truncate patent_claims;
-- truncate patent_images;
-- truncate patent_inventor;
-- truncate patent_description;


CREATE DATABASE patent_db;
USE patent_db;

CREATE TABLE Patent (
    Patent_Id VARCHAR(18) NOT NULL
 ) ENGINE=InnoDB;

select * from patent;