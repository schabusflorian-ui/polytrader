# Debugging White Screen Issue

## Steps to Debug

### 1. Check Browser Console
Open browser dev tools (F12 or Cmd+Option+I) and check Console tab for errors.

Common errors to look for:
- `Cannot read property 'X' of undefined`
- `Module not found`
- `Uncaught TypeError`
- Network request failures

### 2. Check Network Tab
Look at Network tab in dev tools:
- Are API requests failing with 404/500?
- Is backend running on port 8000?
- Check response bodies for error messages

### 3. Console Logging Added
I've added console.log statements in DashboardNew.tsx:
- `[Dashboard] Starting data load...`
- `[Dashboard] Data loaded successfully`
- `[Dashboard] Load error: ...`
- `[Dashboard] Rendering loading state`
- `[Dashboard] Rendering error state: ...`
- `[Dashboard] Rendering main content`

These will help identify where the issue occurs.

### 4. Common Causes

#### Backend Not Running
```bash
# Check if backend is running
curl http://localhost:8000/api/strategies
```

If this fails, start backend:
```bash
cd /Users/florianschabus/polytrader
source venv311/bin/activate
python3 -m uvicorn polytrader.api.main:app --reload --port 8000
```

#### CORS Issues
If you see CORS errors in console, the backend needs to allow requests from localhost:3000.
Check `src/polytrader/api/main.py` has:
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

#### React Component Error
If component throws error during render, ErrorBoundary should catch it.
Look for ErrorBoundary error screen or check console.

#### Missing Dependencies
If white screen with no errors, try:
```bash
cd frontend
rm -rf node_modules package-lock.json
npm install
npm run dev
```

### 5. Test Minimal Route

Try navigating to a simpler page to isolate issue:
- http://localhost:3000/strategies
- http://localhost:3000/data
- http://localhost:3000/alerts

If these work but dashboard doesn't, issue is in DashboardNew.tsx specifically.

### 6. Check App.tsx Rendering

The ErrorBoundary in App.tsx should catch any errors. If you see completely blank screen with no error UI, the issue might be in:
- App.tsx itself
- Navigation component
- index.css loading
- React/ReactDOM not loading

### 7. Quick Test
Open browser console and type:
```javascript
console.log('React loaded:', typeof React !== 'undefined')
console.log('Current URL:', window.location.href)
```

## Most Likely Issues

Given the fixes we just made:

1. **Backend Not Running** (most likely)
   - Solution: Start backend on port 8000

2. **API Endpoints Returning Unexpected Data**
   - DashboardNew expects specific data structures
   - Solution: Check API responses match expected format

3. **Import Error in New Components**
   - WhaleActivityWidget or InsiderRiskWidget imports failing
   - Solution: Check browser console for module errors

## Quick Fix Checklist

- [ ] Backend running on port 8000
- [ ] Browser console open (F12)
- [ ] No red errors in console
- [ ] Network tab shows successful requests
- [ ] See console logs from Dashboard component

## If Still White Screen

Try this minimal test:

1. Comment out all DashboardNew content:
```tsx
export default function DashboardNew() {
  return <div style={{ padding: '2rem' }}><h1>Dashboard Loading Test</h1></div>
}
```

2. If this shows "Dashboard Loading Test", uncomment gradually to find problematic section.

3. If this still shows white screen, issue is in App.tsx or routing.
