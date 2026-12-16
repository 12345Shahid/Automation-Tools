module.exports = {
  apps: [
    {
      name: "art-engine",
      script: "/var/www/art-engine/venv/bin/python3",
      args: "/var/www/art-engine/pipeline.py",
      cwd: "/var/www/art-engine",
      instances: 1,
      autorestart: false,
      watch: false,
      env: {
        PYTHONPATH: "/var/www/art-engine"
      }
    }
  ]
};
