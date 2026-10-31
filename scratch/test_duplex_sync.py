import datetime
import mysql.connector
from decimal import Decimal

def run_test():
    conn_osm = mysql.connector.connect(host='192.168.1.27', port=3306, user='VM5', password='MARKS@123a', database='osm')
    conn_desk = mysql.connector.connect(host='192.168.1.27', port=3306, user='VM5', password='MARKS@123a', database='osm_desktop')

    cur_osm = conn_osm.cursor(dictionary=True)
    cur_desk = conn_desk.cursor(dictionary=True)

    # Disable FK checks during sync
    cur_desk.execute("SET FOREIGN_KEY_CHECKS = 0;")
    cur_osm.execute("SET FOREIGN_KEY_CHECKS = 0;")

    # 1. PULL PAPERS (needed before projects/projectpapers)
    cur_osm.execute("SELECT * FROM papers")
    papers_osm = cur_osm.fetchall()
    pulled_papers = 0
    for p in papers_osm:
        cur_desk.execute("""
        INSERT INTO papers (PaperId, PaperCode, PaperName, PaperNumber, MaxMarks, TotalQuestions, Description, IsActive, UniversityId, CreatedAt, UpdatedAt)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
        PaperCode = VALUES(PaperCode), PaperName = VALUES(PaperName), PaperNumber = VALUES(PaperNumber),
        MaxMarks = VALUES(MaxMarks), TotalQuestions = VALUES(TotalQuestions), Description = VALUES(Description),
        IsActive = VALUES(IsActive), UniversityId = VALUES(UniversityId), UpdatedAt = VALUES(UpdatedAt)
        """, (
            p["PaperId"], p["PaperCode"], p["PaperName"], p["PaperNumber"],
            p["MaxMarks"], p["TotalQuestions"], p.get("Description", ""),
            p["IsActive"], p.get("UniversityId", 1), p.get("CreatedAt"), p.get("UpdatedAt")
        ))
        if cur_desk.rowcount > 0:
            pulled_papers += 1
    conn_desk.commit()
    print(f"Pulled papers: {pulled_papers}")

    # 2. PULL PROJECTS
    cur_osm.execute("SELECT * FROM projects")
    projects_osm = cur_osm.fetchall()
    pulled_projects = 0
    for pr in projects_osm:
        cur_desk.execute("""
        INSERT INTO projects (ProjectId, ProjectName, SessionId, UniversityId, IsActive, CreatedAt, Description, Status, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
        ProjectName = VALUES(ProjectName), SessionId = VALUES(SessionId), UniversityId = VALUES(UniversityId),
        IsActive = VALUES(IsActive), Status = VALUES(Status)
        """, (
            pr["ProjectId"], pr["ProjectName"], pr.get("SessionId", 1), pr.get("UniversityId", 1),
            pr.get("IsActive", 1), pr.get("CreatedAt"), pr["ProjectName"], pr.get("IsActive", 1), pr.get("CreatedAt")
        ))
        if cur_desk.rowcount > 0:
            pulled_projects += 1
    conn_desk.commit()
    print(f"Pulled projects: {pulled_projects}")

    # 3. PULL PROJECTPAPERS
    cur_osm.execute("SELECT * FROM projectpapers")
    pps_osm = cur_osm.fetchall()
    pulled_pps = 0
    for pp in pps_osm:
        cur_desk.execute("""
        INSERT INTO projectpapers (Id, ProjectId, PaperId, CatchNo, QuestionPaperPdfUrl, IsActive, CreatedAt, UpdatedAt)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
        ProjectId = VALUES(ProjectId), PaperId = VALUES(PaperId), CatchNo = VALUES(CatchNo),
        QuestionPaperPdfUrl = VALUES(QuestionPaperPdfUrl), IsActive = VALUES(IsActive), UpdatedAt = VALUES(UpdatedAt)
        """, (
            pp["Id"], pp["ProjectId"], pp["PaperId"], pp.get("CatchNo", ""),
            pp.get("QuestionPaperPdfUrl", ""), pp.get("IsActive", 1), pp.get("CreatedAt"), pp.get("UpdatedAt")
        ))
        if cur_desk.rowcount > 0:
            pulled_pps += 1
    conn_desk.commit()
    print(f"Pulled projectpapers: {pulled_pps}")

    # Restore FK checks
    cur_desk.execute("SET FOREIGN_KEY_CHECKS = 1;")
    cur_osm.execute("SET FOREIGN_KEY_CHECKS = 1;")

    # Verify desk now has Project 5
    cur_desk.execute("SELECT * FROM projects WHERE ProjectId = 5")
    p5 = cur_desk.fetchone()
    print("Project 5 in osm_desktop:", p5)

    cur_desk.execute("SELECT * FROM papers WHERE PaperId IN (10, 11)")
    p10_11 = cur_desk.fetchall()
    print("Papers 10, 11 in osm_desktop:", len(p10_11))

    cur_desk.execute("SELECT * FROM projectpapers WHERE ProjectId = 5")
    pp5 = cur_desk.fetchall()
    print("ProjectPapers for Project 5 in osm_desktop:", len(pp5))

    conn_osm.close()
    conn_desk.close()

if __name__ == "__main__":
    run_test()
