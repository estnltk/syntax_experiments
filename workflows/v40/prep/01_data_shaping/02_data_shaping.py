#!/usr/bin/env python
# coding: utf-8

# ## Adds sentence_id to transaction table
# Useful later on when ner and timex tags need to be added.

import sqlite3
import pandas as pd
import time
from tqdm import tqdm
import argparse
import json
import configparser


def load_config(path):
    """Loads config.
    """
    config = configparser.ConfigParser()
    status = config.read(path) 
    assert status == [path]
    return config


def column_exists(cursor, table, column):
    cursor.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cursor.fetchall())


def data_shaping(conf_file):

    # Variables from conf file
    # database file path
    DB_FILE = conf_file["configuration"]["database"]
    # transaction table to update with status
    TRANSACTION_TABLE = conf_file["configuration"]["transaction_row_table"]
    HEAD_TABLE = conf_file["configuration"]["transaction_head_table"]
    NER_TIMEX_DB = conf_file["configuration"]["ner_timex_db"]
    SENTENCES_DB = conf_file["configuration"]["sentences_db"]

    NER_TABLE = "ner"
    TIMEX_TABLE = "timex"
    SENTENCE_TABLE = "sentences"


    conn = sqlite3.connect(SENTENCES_DB)
    cur = conn.cursor()

    print("Creating indexes...") 
    
    res = pd.read_sql(f"PRAGMA index_list({SENTENCE_TABLE});", conn)
    if not any(res.iloc[i]["name"] == "idx_text_sent_idx" for i in range(len(res))):
        cur.execute(f"""
        CREATE INDEX idx_text_sent_idx
        ON {SENTENCE_TABLE}(text_id, sent_idx);
        """)
        conn.commit()

    conn.close()


    ## Adding sentence_id to transaction_row
    # ### Connect to database
    conn = sqlite3.connect(NER_TIMEX_DB)
    cur = conn.cursor()

    print("Creating indexes...") 
    
    res = pd.read_sql(f"PRAGMA index_list({NER_TABLE});", conn)
    if not any(res.iloc[i]["name"] == "idx_ner_text_sent_idx" for i in range(len(res))):
        cur.execute(f"""
        CREATE INDEX idx_ner_text_sent_idx
        ON {NER_TABLE}(text_id, sent_idx);
        """)
        conn.commit()

    res = pd.read_sql(f"PRAGMA index_list({TIMEX_TABLE});", conn)
    if not any(res.iloc[i]["name"] == "idx_timex_text_sent_idx" for i in range(len(res))):
        cur.execute(f"""
        CREATE INDEX idx_timex_text_sent_idx
        ON {TIMEX_TABLE}(text_id, sent_idx);
        """
        )
        conn.commit

    print(f"Created indexes.")


    ## Adding sentence_id to ner and timex 
    # ### Connect to database
    conn = sqlite3.connect(NER_TIMEX_DB)
    cur = conn.cursor()
    cur.execute(f'ATTACH DATABASE "{SENTENCES_DB}" AS sentences')

    # ### Add sentence_id to tables
    print(f"Adding sentence_id to {NER_TABLE} and {TIMEX_TABLE} tables...")
    start = time.time()

    # add sentence_id column if it doesn't exist
    if not column_exists(cur, NER_TABLE, "sentence_id"):
        cur.execute("ALTER TABLE " + NER_TABLE +  " ADD COLUMN sentence_id INTEGER")

    # add data
    cur.execute(f"""
    UPDATE {NER_TABLE}
    SET sentence_id = (
        SELECT s.id
        FROM {SENTENCE_TABLE} s
        WHERE s.text_id = {NER_TABLE}.text_id AND s.sent_idx = {NER_TABLE}.sent_idx
    )
    WHERE EXISTS (
        SELECT 1
        FROM {SENTENCE_TABLE} s
        WHERE s.text_id = {NER_TABLE}.text_id AND s.sent_idx = {NER_TABLE}.sent_idx
    );
    """
    )

    print(f"Added sentence_id to {NER_TABLE}...")

    conn.commit()

    # add sentence_id column if it doesn't exist
    if not column_exists(cur, TIMEX_TABLE, "sentence_id"):
        cur.execute("ALTER TABLE " + TIMEX_TABLE +  " ADD COLUMN sentence_id INTEGER")

    # add data
    cur.execute(f"""
    UPDATE {TIMEX_TABLE}
    SET sentence_id = (
        SELECT s.id
        FROM {SENTENCE_TABLE} s
        WHERE s.text_id = {TIMEX_TABLE}.text_id AND s.sent_idx = {TIMEX_TABLE}.sent_idx
    )
    WHERE EXISTS (
        SELECT 1
        FROM {SENTENCE_TABLE} s
        WHERE s.text_id = {TIMEX_TABLE}.text_id AND s.sent_idx = {TIMEX_TABLE}.sent_idx
    );
    """
    )

    conn.commit()
    print(f"Added sentence_id to {TIMEX_TABLE}...")
    conn.close()

    end = time.time()
    elapsed_time = end - start
    minutes = int(elapsed_time // 60)
    seconds = int(elapsed_time % 60)
    print(f"Data shaping done in {minutes} minute(s) and {seconds} second(s).")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--conf", required=True, help="Path to config file")
    args = parser.parse_args()

    config = load_config(args.conf)
    data_shaping(config)


if __name__ == "__main__":
    main()






