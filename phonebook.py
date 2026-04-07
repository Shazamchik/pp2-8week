import psycopg2
from connect import DB_host, DB_base, DB_user, DB_pass

def init_db(cur, conn):
    try:
        cur.execute("DROP FUNCTION IF EXISTS insert_many_contacts(text[], text[]);")
        conn.commit()
    except:
        conn.rollback()
        cur.execute("DROP PROCEDURE IF EXISTS insert_many_contacts(text[], text[]);")
        conn.commit()
    
    cur.execute("DROP PROCEDURE IF EXISTS insert_many_contacts(text[], text[], text[], text[], text[]);")
    cur.execute("DROP FUNCTION IF EXISTS get_contacts_paginated(integer, integer);")
    conn.commit()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS phonebook (
        id SERIAL PRIMARY KEY,
        name VARCHAR(50) NOT NULL,
        phone VARCHAR(20) UNIQUE NOT NULL
    );
    """)

    cur.execute("""
    CREATE OR REPLACE FUNCTION get_contacts_by_pattern(p_pattern TEXT)
    RETURNS TABLE (id INTEGER, name VARCHAR(100), phone VARCHAR(20)) AS $$
    BEGIN
        RETURN QUERY 
        SELECT c.id, c.name, c.phone 
        FROM phonebook c
        WHERE c.name ILIKE '%' || p_pattern || '%'
           OR c.phone ILIKE '%' || p_pattern || '%';
    END;
    $$ LANGUAGE plpgsql;
    """)

    cur.execute("""
    CREATE OR REPLACE FUNCTION get_contacts_paginated(p_limit INTEGER, p_offset INTEGER)
    RETURNS TABLE (id INTEGER, name VARCHAR(100), phone VARCHAR(20)) AS $$
    BEGIN
        RETURN QUERY 
        SELECT c.id, c.name, c.phone 
        FROM phonebook c
        ORDER BY c.name
        LIMIT p_limit 
        OFFSET p_offset;
    END;
    $$ LANGUAGE plpgsql;
    """)

    cur.execute("""
    CREATE OR REPLACE PROCEDURE upsert_contact(p_name VARCHAR(100), p_phone VARCHAR(20))
    LANGUAGE plpgsql AS $$
    BEGIN
        IF EXISTS (SELECT 1 FROM phonebook WHERE name = p_name) THEN
            UPDATE phonebook SET phone = p_phone WHERE name = p_name;
        ELSE
            INSERT INTO phonebook (name, phone) VALUES (p_name, p_phone);
        END IF;
    END;
    $$;
    """)

    cur.execute("""
    CREATE OR REPLACE FUNCTION insert_many_contacts(p_names TEXT[], p_phones TEXT[])
    RETURNS TABLE (invalid_name TEXT, invalid_phone TEXT, reason TEXT) AS $$
    DECLARE
        i INTEGER;
    BEGIN
        IF array_length(p_names, 1) IS NULL THEN RETURN; END IF;
        FOR i IN 1..array_length(p_names, 1) LOOP
            IF p_phones[i] IS NULL OR p_phones[i] !~ '^\\+?[0-9]+$' THEN
                invalid_name := p_names[i];
                invalid_phone := p_phones[i];
                reason := 'Invalid format';
                RETURN NEXT;
            ELSE
                IF EXISTS (SELECT 1 FROM phonebook WHERE name = p_names[i]) THEN
                    UPDATE phonebook SET phone = p_phones[i] WHERE name = p_names[i];
                ELSE
                    INSERT INTO phonebook (name, phone) VALUES (p_names[i], p_phones[i]);
                END IF;
            END IF;
        END LOOP;
    END;
    $$ LANGUAGE plpgsql;
    """)

    cur.execute("""
    CREATE OR REPLACE PROCEDURE delete_contact_by_identifier(p_identifier TEXT)
    LANGUAGE plpgsql AS $$
    BEGIN
        DELETE FROM phonebook WHERE name = p_identifier OR phone = p_identifier;
    END;
    $$;
    """)
    conn.commit()

conn = psycopg2.connect(host=DB_host, database=DB_base, user=DB_user, password=DB_pass)
cur = conn.cursor()
init_db(cur, conn)

while True:
    print("\n------ PhoneBook (F/P) ------")
    print("1. Search by pattern")
    print("2. Add/Update single contact (upsert)")
    print("3. Add many contacts with validation")
    print("4. Show contacts with pagination")
    print("5. Delete contact by name or phone")
    print("6. Exit")
    ch = input("Select: ")

    try:
        if ch == "1":
            p = input("pattern: ")
            cur.execute("SELECT * FROM get_contacts_by_pattern(%s);", (p,))
            print(cur.fetchall())

        elif ch == "2":
            n = input("name: ")
            ph = input("phone: ")
            cur.execute("CALL upsert_contact(%s,%s);", (n, ph))
            conn.commit()
            print("Done")

        elif ch == "3":
            name_input = input("names (comma): ")
            phone_input = input("phones (comma): ")
            names = [n.strip() for n in name_input.split(',') if n.strip()]
            phones = [p.strip() for p in phone_input.split(',') if p.strip()]
            if len(names) != len(phones):
                print("Error: Length mismatch")
                continue
            cur.execute("SELECT * FROM insert_many_contacts(%s, %s);", (names, phones))
            errs = cur.fetchall()
            conn.commit()
            if errs:
                print("Skipped invalid contacts:")
                for e in errs: print(f"Error: {e[0]} - {e[1]} ({e[2]})")
            else:
                print("Bulk Success")

        elif ch == "4":
            l = int(input("limit: "))
            o = int(input("offset: "))
            cur.execute("SELECT * FROM get_contacts_paginated(%s,%s);", (l, o))
            print(cur.fetchall())

        elif ch == "5":
            val = input("name/phone to delete: ")
            cur.execute("CALL delete_contact_by_identifier(%s);", (val,))
            conn.commit()
            print("Deleted")

        elif ch == "6":
            break
            
    except Exception as e:
        conn.rollback()
        print("Error:", e)

cur.close()
conn.close()