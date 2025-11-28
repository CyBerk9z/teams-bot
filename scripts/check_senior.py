import asyncio
import os
import json
from dotenv import load_dotenv
# Add project root to path
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Load env
load_dotenv()

from app.db.tenant_prisma.prisma import Prisma as TenantClient

async def main():
    TENANT_DB_URL = os.environ.get("TENANT_DB_URL")
    if not TENANT_DB_URL:
        print("TENANT_DB_URL is not set")
        return

    print(f"Connecting to: {TENANT_DB_URL}")
    client = TenantClient(datasource={"url": TENANT_DB_URL})
    await client.connect()
    
    try:
        seniors = await client.senior.find_many()
        for s in seniors:
            print(f"Found Senior: ID={s.id}, Name={s.name}")
    finally:
        await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())
