from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from database import SessionLocal, URLItem
import redis
import hashlib
import os

app = FastAPI(title="High-Throughput URL Shortener")

# Connect to Redis (The Cache)
# It uses the environment variable if inside Docker, else localhost
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
cache = redis.Redis(host=REDIS_HOST, port=6379, db=0, decode_responses=True)

# Dependency to connect to the Database
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# --- THE ENDPOINTS ---

@app.post("/shorten")
def shorten_url(long_url: str, db: Session = Depends(get_db)):
    """
    Takes a long URL, hashes it to create a 6-character short code, and saves it.
    """
    # 1. Generate a unique 6-character hash
    hash_object = hashlib.md5(long_url.encode())
    short_code = hash_object.hexdigest()[:6]

    # 2. Check if it already exists in the Database
    existing_url = db.query(URLItem).filter(URLItem.short_code == short_code).first()
    if existing_url:
        return {"short_url": f"http://localhost:8000/{short_code}"}

    # 3. Save to Database
    new_url = URLItem(short_code=short_code, long_url=long_url)
    db.add(new_url)
    db.commit()
    
    return {"short_url": f"http://localhost:8000/{short_code}"}

@app.get("/{short_code}")
def redirect_to_url(short_code: str, db: Session = Depends(get_db)):
    """
    When a user clicks the short link, redirect them to the original URL.
    This demonstrates CACHING for high-performance reads.
    """
    # 1. Check Redis Cache First (Lightning Fast! ⚡)
    cached_url = cache.get(short_code)
    if cached_url:
        print("🟢 CACHE HIT! Fetching from Redis.")
        return RedirectResponse(url=cached_url)

    # 2. If not in Cache, check Database (Slower 🐢)
    print("🔴 CACHE MISS! Fetching from Database.")
    db_url = db.query(URLItem).filter(URLItem.short_code == short_code).first()
    
    if not db_url:
        raise HTTPException(status_code=404, detail="URL not found")

    # 3. Save it to Cache for the next person (Expires in 60 seconds)
    cache.setex(short_code, 60, db_url.long_url)

    # 4. Redirect the user
    return RedirectResponse(url=db_url.long_url)