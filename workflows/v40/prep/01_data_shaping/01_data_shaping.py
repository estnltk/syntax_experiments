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

    ## Adding sentence_id to transaction_row
    # ### Connect to database
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()

    print("Creating indexes...") 
    
    res = pd.read_sql(f"PRAGMA index_list({HEAD_TABLE});", conn)
    if not any(res.iloc[i]["name"] == "idx_head_id" for i in range(len(res))):
        cur.execute(f"""
        CREATE INDEX idx_head_id
        ON {HEAD_TABLE}(id);
        """)
        conn.commit()

    res = pd.read_sql(f"PRAGMA index_list({TRANSACTION_TABLE});", conn)
    if not any(res.iloc[i]["name"] == "idx_transaction_head_id" for i in range(len(res))):
        cur.execute(f"""
        CREATE INDEX idx_transaction_head_id
        ON {TRANSACTION_TABLE}(head_id);
        """
        )
        conn.commit

    print(f"Created indexes.")

    # ### Add sentence_id to transaction table
    print(f"Adding sentence_id to {TRANSACTION_TABLE}...")
    start = time.time()

    # add sentence_id column if it doesn't exist
    if not column_exists(cur, TRANSACTION_TABLE, "sentence_id"):
        cur.execute("ALTER TABLE " + TRANSACTION_TABLE +  " ADD COLUMN sentence_id INTEGER")

    # add data
    cur.execute(f"""
    UPDATE {TRANSACTION_TABLE}
    SET sentence_id = (
        SELECT th.sentence_id
        FROM {HEAD_TABLE} th
        WHERE th.id = {TRANSACTION_TABLE}.head_id
    )
    WHERE EXISTS (
        SELECT 1
        FROM {HEAD_TABLE} th
        WHERE th.id = {TRANSACTION_TABLE}.head_id
    );
    """
    )

    conn.commit()
    conn.close()
    print(f"Added sentence_id to {TRANSACTION_TABLE}...")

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






