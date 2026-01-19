# Security Guidelines - API Keys and Secrets

## ✅ API Keys Stored Securely

Your broker API credentials have been configured:

- **API Key:** Stored in `.env` file
- **Secret:** Stored in `.env` file  
- **Passphrase:** Stored in `.env` file

## 🔒 Security Measures in Place

### 1. `.env` File Protection

✅ **`.env` is in `.gitignore`** - The file is explicitly ignored by git:
- Listed twice in `.gitignore` (lines 27 and 62)
- Also ignores `.env.local` and other variants

✅ **Git Status Verified** - `.env` is not tracked by git

### 2. Configuration Updates

✅ **Added `broker_api_passphrase` field** to `Settings` class in `config.py`

✅ **Settings will load from `.env`** automatically via Pydantic Settings

### 3. Best Practices

- ✅ Never commit `.env` file
- ✅ Never log API keys or secrets
- ✅ Use environment variables in production
- ✅ Rotate keys if exposed

## 📝 Manual Setup (If Needed)

If the `.env` file wasn't created automatically, create it manually:

```bash
cat > .env << 'EOF'
# Polytrader Configuration
# DO NOT COMMIT THIS FILE

# Broker API
BROKER_API_KEY=019bc616-6f43-79cf-8075-000949d12785
BROKER_API_SECRET=igkl2L2wH1Zy-T7SDEsz-pUgTV15sY_7vi_JjbBMq38=
BROKER_API_PASSPHRASE=e0995051c5e283ef2919fdeb74d75d40e0212f60080bb19e96139bf5fc08230e
BROKER_API_URL=

# ... (other settings)
EOF
```

## ⚠️ Important Reminders

1. **Never commit `.env`** - Always check `git status` before committing
2. **Use `.env.example`** - Template file (without real keys) can be committed
3. **Rotate keys if exposed** - If keys are ever committed, rotate them immediately
4. **Use secrets manager in production** - For production, use AWS Secrets Manager, HashiCorp Vault, etc.

## 🔍 Verification Commands

Check that `.env` is properly ignored:
```bash
git check-ignore .env          # Should output: .env
git status --porcelain | grep .env  # Should output nothing
```

## 📚 Usage in Code

The API keys are automatically loaded via Settings:

```python
from polytrader.core import get_settings

settings = get_settings()
api_key = settings.broker_api_key
secret = settings.broker_api_secret
passphrase = settings.broker_api_passphrase
```

**Never log these values!** The `get_database_url_safe()` method shows how to mask sensitive data in logs.
