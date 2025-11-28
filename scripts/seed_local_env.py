import asyncio
import os
import json
from dotenv import load_dotenv
from datetime import datetime

# Add project root to path
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Load env
load_dotenv()

from app.db.master_prisma.prisma import Prisma as MasterClient
from app.db.tenant_prisma.prisma import Prisma as TenantClient

async def main():
    # Constants
    TEAMS_TENANT_ID = "46fb4753-6edd-4a22-86f3-2a01129133d0"
    SERVICE_URL = "https://smba.trafficmanager.net/jp/46fb4753-6edd-4a22-86f3-2a01129133d0/"
    
    # Use the one from .env or hardcode for safety in dev
    COMPANY_ID = "5d6d5e29-26b7-4f25-8fd5-c5d1735ce0b1" # Target Company ID
    COMPANY_NAME = "Dev Company 5d6d"
    # SERVER_NAME must match the prefix of POSTGRES_HOST in .env
    # POSTGRES_HOST=saixgen-teamsbot.postgres.database.azure.com
    SERVER_NAME = "saixgen-teamsbot" 
    
    MASTER_DB_URL = os.environ.get("MASTER_DB_URL")
    TENANT_DB_URL = os.environ.get("TENANT_DB_URL")
    
    print(f"Seeding data for Tenant: {TEAMS_TENANT_ID}")
    print(f"Using Master DB URL: {MASTER_DB_URL}")
    print(f"Using Tenant DB URL: {TENANT_DB_URL}")

    # 1. Setup Tenant Data (Company, Senior)
    # We need to connect to the tenant DB.
    t_client = TenantClient(datasource={"url": TENANT_DB_URL}) 
    await t_client.connect()
    
    try:
        # Resolve conflict: Find if any company is using this server name
        existing_company_by_server = await t_client.company.find_unique(where={"companyServerName": SERVER_NAME})
        
        if existing_company_by_server:
            print(f"Found existing company using server name '{SERVER_NAME}': {existing_company_by_server.id}")
            if existing_company_by_server.id != COMPANY_ID:
                print("Deleting existing company to resolve server name conflict...")
                # Delete seniors first
                await t_client.senior.delete_many(where={"companyId": existing_company_by_server.id})
                # Delete company
                await t_client.company.delete(where={"id": existing_company_by_server.id})
                print("Deleted conflict company.")
            else:
                print("Existing company matches target ID. Skipping deletion.")

        # Create Company (Upsert-like logic)
        company = await t_client.company.find_unique(where={"id": COMPANY_ID})
        if not company:
            print("Creating Company...")
            company = await t_client.company.create(
                data={
                    "id": COMPANY_ID,
                    "companyName": COMPANY_NAME,
                    "companyServerName": SERVER_NAME, 
                    "promptTemplate": "You are a helpful assistant.",
                }
            )
        else:
            print(f"Company already exists: {company.id}")
        
        # Create Senior
        senior = await t_client.senior.find_first(where={"companyId": COMPANY_ID})
        if not senior:
            print("Creating Senior...")
            await t_client.senior.create(
                data={
                    "name": "Taro Tanaka",
                    "profile": json.dumps({"role": "Expert", "tone": "Formal"}),
                    "company": {"connect": {"id": COMPANY_ID}}
                }
            )
        else:
            print(f"Senior already exists: {senior.name}")

    except Exception as e:
        print(f"Error seeding tenant data: {e}")
        # Don't raise yet, try to finish master data if possible? No, safer to fail.
        raise
    finally:
        await t_client.disconnect()

    # 2. Setup Master Data (Tenants, TeamsWorkspace)
    m_client = MasterClient(datasource={"url": MASTER_DB_URL})
    await m_client.connect()
    
    try:
        # Resolve conflict: Find if any tenant is using this server name
        existing_tenant_by_server = await m_client.tenants.find_unique(where={"companyServerName": SERVER_NAME})
        
        if existing_tenant_by_server:
            print(f"Found existing master tenant using server name '{SERVER_NAME}': {existing_tenant_by_server.id}")
            if existing_tenant_by_server.companyId != COMPANY_ID:
                print("Deleting existing master tenant to resolve server name conflict...")
                # Delete associated workspaces first
                await m_client.teamsworkspace.delete_many(where={"tenantId": existing_tenant_by_server.id})
                # Delete tenant
                await m_client.tenants.delete(where={"id": existing_tenant_by_server.id})
                print("Deleted conflict master tenant.")
            else:
                print("Existing master tenant matches target ID. Skipping deletion.")

        # Create Tenant
        tenant = await m_client.tenants.find_unique(where={"companyId": COMPANY_ID})
        if not tenant:
            print("Creating Master Tenant record...")
            tenant = await m_client.tenants.create(
                data={
                    "companyName": COMPANY_NAME,
                    "companyId": COMPANY_ID,
                    "companyServerName": SERVER_NAME,
                    "allowedDomains": ["example.com"]
                }
            )
        else:
            print(f"Master Tenant record exists: {tenant.id}")

        # Create Workspace
        workspace = await m_client.teamsworkspace.find_unique(where={"teamsTenantId": TEAMS_TENANT_ID})
        if not workspace:
            print("Creating Teams Workspace...")
            await m_client.teamsworkspace.create(
                data={
                    "teamsTenantId": TEAMS_TENANT_ID,
                    "serviceUrl": SERVICE_URL,
                    "installedAt": datetime.now(),
                    "tenantId": tenant.id
                }
            )
        else:
            print("Teams Workspace exists.")
            if workspace.tenantId != tenant.id:
                print("Updating Workspace linkage...")
                await m_client.teamsworkspace.update(
                    where={"id": workspace.id},
                    data={"tenantId": tenant.id}
                )

    except Exception as e:
        print(f"Error seeding master data: {e}")
        raise
    finally:
        await m_client.disconnect()
        
    print("Seeding complete.")

if __name__ == "__main__":
    asyncio.run(main())
