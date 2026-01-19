# Polytrader Frontend

Simple React + TypeScript frontend for Polytrader internal interfaces.

## Setup

1. Install dependencies:
```bash
npm install
```

2. Start development server:
```bash
npm run dev
```

The frontend will be available at http://localhost:3000

## Building

To build for production:
```bash
npm run build
```

## Features

- Dashboard with overview stats
- Strategy validation and management
- Data inspection (markets, signals, orders, trades, positions)
- Performance monitoring with charts
- Strategy testing interface

## API

The frontend expects the backend API to be running on http://localhost:8000 (configured in vite.config.ts proxy).
