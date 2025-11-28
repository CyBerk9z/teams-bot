import asyncio
import httpx
import os
from dotenv import load_dotenv

# Load env
load_dotenv()

EXTERNAL_API_BASE = os.getenv("EXTERNAL_COMPANY_API_BASE_URL", "").rstrip("/") # Base URL for external services
COMPANY_ID = "5d6d5e29-26b7-4f25-8fd5-c5d1735ce0b1" # Your target Company ID

async def check_endpoint(client, path, params=None):
    url = f"{EXTERNAL_API_BASE}{path}" # Remove extra /api/v1/company/ if it's already in base
    if not url.startswith(EXTERNAL_API_BASE): # Make sure to use the correct base
        url = f"https://inthub-fjfjehdsc4akamdg.japaneast-01.azurewebsites.net{path}" # Fallback if base is too specific
    print(f"Checking: {url}, Params: {params}")
    try:
        response = await client.get(url, params=params)
        print(f"Status: {response.status_code}")
        if response.status_code == 200:
            print(f"Response: {response.json()}")
            return True
        else:
            print(f"Error: {response.text}")
            return False
    except Exception as e:
        print(f"Exception: {e}")
        return False

async def main():
    print(f"Base URL: {EXTERNAL_API_BASE}")
    
    async with httpx.AsyncClient() as client:
        # Check the correct endpoint provided by user
        print("\n--- Checking /api/v1/company/{id}/senpai ---")
        # Note: Base URL in .env already has /api/v1/company/, so we need to be careful not to duplicate
        # But earlier check showed EXTERNAL_API_BASE is just the domain.
        # Let's try the full path from root.
        
        target_path = f"/api/v1/company/{COMPANY_ID}/senpai"
        await check_endpoint(client, target_path)

if __name__ == "__main__":
    asyncio.run(main())
