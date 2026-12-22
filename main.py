import json
import os
import mysql.connector
from mysql.connector import Error
from scraper import heist_patent, drop_the_loot, MAX_PATENTS
from opening import connect_to_database 

# Keeping these ordered so foreign keys don't choke during a wipe
BLOCKS = [
    "patent_inventor",
    "patent_assignee",
    "patent_description",
    "patent_classifications",
    "patent_claims",
    "patent_images",
    "patent_intro"  
]

def wipe_the_tables(plug):
    cur = plug.cursor()
    try:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
        for block in BLOCKS:
            cur.execute(f"TRUNCATE TABLE {block};")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
        plug.commit()
    except Error as e:
        print(f" Wiping tables failed: {e}")
    finally:
        cur.close()

def grab_patent(pid):
    # Calling the newly renamed scraper functions here
    raw_loot = heist_patent(pid)
    temp_file = drop_the_loot(raw_loot)

    try:
        with open(temp_file, "r", encoding="utf-8") as f:
            patent_data = json.load(f)
    finally:
        if os.path.exists(temp_file):
            os.remove(temp_file)
            print(" Temp file cleared out.")

    return patent_data

def dump_into_db(plug, loot):
    cur = plug.cursor()
    try:
        pid = loot.get("patent_id")

        q_intro = """
            INSERT INTO patent_intro (Patent_Id, Patent_title, Patent_Abstract, Applied_in, Country)
            VALUES (%s, %s, %s, %s, %s);
        """
        cur.execute(q_intro, (
            pid,
            loot.get("title")[:255] if loot.get("title") else None,
            loot.get("abstract"),
            loot.get("application_date")[:10] if loot.get("application_date") else None,
            loot.get("country")[:22] if loot.get("country") else None
        ))

        q_inv = "INSERT INTO patent_inventor (Patent_Id, Inventor) VALUES (%s, %s);"
        for inv in (loot.get("inventors") or []):
            cur.execute(q_inv, (pid, inv[:30] if inv else inv))

        q_asg = "INSERT INTO patent_assignee (Assignee, Patent_Id) VALUES (%s, %s);"
        for asg in (loot.get("assignee") or []):
            cur.execute(q_asg, (asg[:30] if asg else asg, pid))

        desc_stuff = loot.get("description_subsections") or {}
        q_desc = """
            INSERT INTO patent_description (Patent_Id, Claim_of_priority, Copyright_notice, Background)
            VALUES (%s, %s, %s, %s);
        """
        cur.execute(q_desc, (
            pid,
            desc_stuff.get("claim_of_priority", "Not found."),
            desc_stuff.get("copyright_notice", "Not found."),
            desc_stuff.get("background", "Not found.")
        ))

        q_class = "INSERT INTO patent_classifications (Classification_title, Classification, Patent_Id) VALUES (%s, %s, %s);"
        for raw_c in (loot.get("classifications") or []):
            raw_c = raw_c.strip()
            if " " in raw_c:
                t_part, d_part = raw_c.split(" ", 1)
            elif ":" in raw_c:
                t_part, d_part = raw_c.split(":", 1)
            else:
                t_part = raw_c
                d_part = "No extra details found."

            cur.execute(q_class, (t_part.strip()[:50], d_part.strip(), pid))

        q_claims = "INSERT INTO patent_claims (Claims, Patent_Id) VALUES (%s, %s);"
        claims_list = loot.get("claims")
        
        if isinstance(claims_list, list):
            for claim in claims_list:
                if claim.strip():
                    cur.execute(q_claims, (claim, pid))
        else:
            cur.execute(q_claims, (str(claims_list), pid))

        q_img = "INSERT INTO patent_images (Image_link, Patent_Id) VALUES (%s, %s);"
        for url in (loot.get("images") or []):
            cur.execute(q_img, (url[:125] if url else url, pid))

        plug.commit()
        print(f" Saved data for {pid}.")
        
    except Error as e:
        plug.rollback()
        print(f" Database blew up for {loot.get('patent_id')}, rolling back: {e}")
    finally:
        cur.close()

def make_grid(t_name, headers, rows):
    if not headers:
        return
        
    clean_rows = []
    for r in rows:
        clean_r = []
        for cell in r:
            val = str(cell) if cell is not None else 'NULL'
            if len(val) > 55: 
                val = val[:52] + "..."
            clean_r.append(val)
        clean_rows.append(clean_r)

    widths = [len(h) for h in headers]
    for r in clean_rows:
        for idx, cell in enumerate(r):
            widths[idx] = max(widths[idx], len(cell))

    border = "+" + "+".join(["-" * (w + 2) for w in widths]) + "+"
    head_str = "|" + "|".join([f" {headers[i].ljust(widths[i])} " for i in range(len(headers))]) + "|"

    print(f"\nTable: {t_name}")
    print(border)
    print(head_str)
    print(border)
    
    if not clean_rows:
        print("|" + " Empty Set ".center(sum(widths) + (len(widths) * 3) - 1) + "|")
    else:
        for r in clean_rows:
            row_line = "|" + "|".join([f" {r[i].ljust(widths[i])} " for i in range(len(r))]) + "|"
            print(row_line)
        print(border)
    cnt = len(clean_rows)
    print(f"{cnt} row{'s' if cnt != 1 else ''} found\n")

def show_everything(plug):
    cur = plug.cursor()
    try:
        order = [
            "patent_intro", "patent_inventor", "patent_assignee", 
            "patent_description", "patent_classifications", 
            "patent_claims", "patent_images"
        ]
        for t in order:
            cur.execute(f"SELECT * FROM {t};")
            rows = cur.fetchall()
            headers = [col[0] for col in cur.description]
            make_grid(t, headers, rows)
            
    except Error as e:
        print(f" Grid print broke: {e}")
    finally:
        cur.close()

def get_pids():
    while True:
        raw = input(f"How many patent IDs this round? (1-{MAX_PATENTS}, or 'exit'): ").strip()
        if raw.lower() == 'exit':
            return None
        if not raw.isdigit():
            print(f" Put a number between 1 and {MAX_PATENTS}, or type 'exit'.")
            continue
        cnt = int(raw)
        if cnt < 1 or cnt > MAX_PATENTS:
            print(f" Bad range. Enter 1 to {MAX_PATENTS}.")
            continue
        break

    pids = []
    for i in range(1, cnt + 1):
        while True:
            pid = input(f"Enter Patent ID #{i}: ").strip()
            if pid:
                pids.append(pid)
                break
            print(" Can't be empty.")
    return pids

def main():
    session = connect_to_database()
    
    if not session or not session.is_connected():
        print(" DB connection dead.")
        return

    session.autocommit = False

    print(" Connected to DB.")
    wipe_the_tables(session)

    while True:
        pids = get_pids()

        if pids is None:
            wipe_the_tables(session)
            print(" Flushed tables and closing down.")
            break

        wipe_the_tables(session)

        good_runs = 0
        for pid in pids:
            try:
                print(f"\n Working on patent: {pid}...")
                loot = grab_patent(pid)
                dump_into_db(session, loot)
                good_runs += 1
            except Exception as e:
                print(f"\n Everything broke for {pid}: {e}")

        print(f"\n Done. {good_runs}/{len(pids)} patents saved.")
        show_everything(session)

    if session.is_connected():
        session.close()

if __name__ == "__main__":
    main()