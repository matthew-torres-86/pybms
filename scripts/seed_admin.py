"""Create bootstrap admin user."""
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.db.models import Base
from app.db.crud.users import create_user, get_user_by_username
from app.auth.local import hash_password


async def main():
    """Create initial admin user for bootstrap."""
    # Use the correct database URL (matches app/settings.py)
    db_url = "sqlite+aiosqlite:///./data/dart-bms.db"
    
    # Create async engine
    engine = create_async_engine(
        db_url,
        echo=False,
        connect_args={"check_same_thread": False},
    )
    
    # Create all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    # Create session factory
    AsyncSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    
    # Create or verify admin user
    async with AsyncSessionLocal() as db:
        try:
            # Check if admin already exists
            existing_admin = await get_user_by_username(db, "admin")
            
            if existing_admin:
                print("✓ Admin user already exists!")
                print()
                print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                print("Existing Credentials:")
                print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                print(f"  Username: {existing_admin.username}")
                print(f"  Email: {existing_admin.email}")
                print(f"  Role: {existing_admin.role}")
                print()
                print("To change the password, login first then use:")
                print("  POST /api/auth/password with old and new passwords")
            else:
                # Create new admin user
                admin = await create_user(
                    db,
                    username="admin",
                    email="admin@example.com",
                    display_name="Administrator",
                    password_hash=hash_password("CHANGEME123"),
                    role="admin",
                    is_saml_user=False,
                )
                # IMPORTANT: Must commit to persist to database
                await db.commit()
                
                print("✓ Created admin user successfully!")
                print()
                print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                print("Login Credentials:")
                print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                print(f"  Username: {admin.username}")
                print(f"  Password: CHANGEME123")
                print(f"  Role:     {admin.role}")
                print()
                print("⚠️  IMPORTANT SECURITY NOTES:")
                print("  1. Change this password on first login!")
                print("  2. Use a strong password in production")
                print("  3. Never commit credentials to version control")
            
            print()
            print("To login:")
            print("  1. Start server: poetry run uvicorn app.main:app --reload")
            print("  2. Go to: http://localhost:8000/docs")
            print("  3. Click POST /api/auth/login")
            print("  4. Enter your credentials")
            
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
            raise
        finally:
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
