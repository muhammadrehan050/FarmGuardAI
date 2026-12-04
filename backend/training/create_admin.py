import argparse
import os
import bcrypt
from pymongo import MongoClient
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc)


def main():
    ap = argparse.ArgumentParser(description='Create or update a FarmGuardAI administrator account.')
    ap.add_argument('--email', required=True)
    ap.add_argument('--password', required=True)
    ap.add_argument('--name', default='FarmGuardAI Admin')
    args = ap.parse_args()
    if len(args.password) < 12:
        raise SystemExit('Admin password must be at least 12 characters.')
    uri = os.getenv('MONGO_URI', 'mongodb://mongo:27017/farmguard')
    database = MongoClient(uri).get_default_database()
    email = args.email.strip().lower()
    database.users.update_one(
        {'email': email},
        {'$set': {
            'name': args.name.strip(),
            'email': email,
            'password_hash': bcrypt.hashpw(args.password.encode(), bcrypt.gensalt()),
            'role': 'admin',
            'status': 'active',
            'updated_at': now(),
        }, '$setOnInsert': {'created_at': now()}},
        upsert=True,
    )
    print(f'Admin account ready: {email}')


if __name__ == '__main__':
    main()
