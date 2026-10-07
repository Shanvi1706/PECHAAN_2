/**
 * PECHAAN 2.0 — PM2 Process & Log Management Configuration
 * Documentation: https://pm2.keymetrics.io/docs/usage/log-management/
 *
 * Commands:
 *   pm2 start ecosystem.config.cjs          — Start backend & frontend services
 *   pm2 logs                                — Stream all application logs in realtime
 *   pm2 logs pechaan-backend                — Stream backend logs only
 *   pm2 logs --json                         — Output logs in JSON format
 *   pm2 flush                               — Clear/empty all PM2 log files
 *   pm2 monit                               — Terminal monitoring dashboard
 *
 * Automatic Log Rotation:
 *   pm2 install pm2-logrotate
 *   pm2 set pm2-logrotate:max_size 10M
 *   pm2 set pm2-logrotate:retain 10
 *   pm2 set pm2-logrotate:compress true
 */

module.exports = {
  apps: [
    {
      name: 'pechaan-backend',
      script: process.platform === 'win32' ? './venv/Scripts/uvicorn.exe' : './venv/bin/uvicorn',
      args: 'backend.main:app --host 0.0.0.0 --port 8000',
      cwd: __dirname,
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      time: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      error_file: './logs/backend-error.log',
      out_file: './logs/backend-out.log',
      log_file: './logs/backend-combined.log',
      merge_logs: true,
      env: {
        NODE_ENV: 'production',
        PYTHONUNBUFFERED: '1'
      }
    },
    {
      name: 'pechaan-frontend',
      script: 'npm',
      args: 'run dev -- --host 0.0.0.0 --port 5173',
      cwd: './frontend',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '500M',
      time: true,
      log_date_format: 'YYYY-MM-DD HH:mm:ss Z',
      error_file: '../logs/frontend-error.log',
      out_file: '../logs/frontend-out.log',
      merge_logs: true,
      env: {
        NODE_ENV: 'development'
      }
    }
  ]
};
