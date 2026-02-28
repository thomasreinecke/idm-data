# main.py
import os
import sys
from dotenv import load_dotenv

def main():
    # Load environment variables from .env file
    # explicitly looking for .env in current directory
    load_dotenv(override=True)
    
    # Validate critical env vars early
    if not os.getenv("IDM_USERNAME"):
        print("❌ Error: IDM_USERNAME not found in environment.")
        print("Please check your .env file.")
        sys.exit(1)

    # Import engine after env is loaded
    from src.sync_engine import SyncEngine

    try:
        engine = SyncEngine()
        engine.run()
    except KeyboardInterrupt:
        print("\n⚠️ Process interrupted by user. Resume later.")
        sys.exit(0)
    except Exception:
        sys.exit(1)

if __name__ == "__main__":
    main()