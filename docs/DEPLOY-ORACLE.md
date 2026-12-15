# Deploying TendAI on an Oracle Cloud VM in India (Always Free)

Why: some tender portals (Delhi, CPPP) cut the connection from foreign or some hosting addresses. A server in Mumbai or Hyderabad is the
cheapest thing to try. **Run the coverage test (step 8) before you move your real data**, because a data-centre address in India is not
guaranteed to be accepted either.

Time: about 45 minutes. Cost: nothing on the Always Free tier (a card is needed to verify your identity).

## 1. Create the Oracle account
1. Sign up at cloud.oracle.com ("Start for free"). Use the card and address in your own name.
2. **Home region: choose India West (Mumbai) or India South (Hyderabad).** It cannot be changed later, and Always Free resources exist only there.
3. Wait for the "account ready" email. Oracle sometimes takes a few hours to approve a new account.

## 2. Create the VM
Console menu > Compute > Instances > Create instance.
- **Image:** Canonical Ubuntu 24.04 (or 22.04).
- **Shape** > Change shape:
  - Best: **Ampere (ARM) VM.Standard.A1.Flex**, 2 OCPUs and 12 GB memory (the free allowance is up to 4 OCPUs and 24 GB in total). If it says "Out of capacity", try again later or in another availability domain.
  - Fallback: **VM.Standard.E2.1.Micro** (AMD, 1 GB memory). It runs the app, but building the image needs the swap file in step 4.
- **Networking:** keep "Assign a public IPv4 address" ticked.
- **SSH keys:** choose "Generate a key pair" and **download the private key** (keep it safe; it is the only way in), or paste your own public key.
- Boot volume: 50 GB is plenty (free allowance is 200 GB in total).
- Create, then note the **Public IP address**.

## 3. Open the web ports in Oracle's network
Instance page > Subnet > Security List > Add Ingress Rules (two rules):
- Source CIDR `0.0.0.0/0`, protocol TCP, destination port `80`
- Source CIDR `0.0.0.0/0`, protocol TCP, destination port `443`

(Port 22 for SSH is already open. Do not open 8000: only Caddy talks to the app.)

## 4. Connect and prepare the server
From your computer (Windows 10/11 PowerShell, macOS or Linux terminal):
```
ssh -i path/to/the-private-key ubuntu@PUBLIC_IP
```
On the server:
```
# Ubuntu images on Oracle also block ports with a local firewall: open 80 and 443
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo apt-get update && sudo apt-get install -y netfilter-persistent iptables-persistent
sudo netfilter-persistent save

# Docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit
```
Log in again (so the docker group applies). **Only on the 1 GB AMD shape**, add swap before building:
```
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

## 5. Point your domain at the server
At your DNS provider (where qmsofts.com is managed) add an **A record**: `tendai` (for tendai.qmsofts.com) > the VM's public IP.
Do this when you are ready to switch. Until DNS points here, HTTPS cannot start. If you want to test first, use a different name such as `tendai2`.

## 6. Get the code and settings onto the server
```
git clone https://github.com/manzoorqirat-boop/Contractors-Tendor.git
cd Contractors-Tendor/deploy/oracle
cp env.example .env && chmod 600 .env
nano .env        # fill in the domain, APP_PASSWORD, SECRET_KEY, BREVO_API_KEY, MAIL_FROM and your other settings
```
Make `SECRET_KEY` a long random string (for example the output of `openssl rand -hex 32`). Copy the other values from your Railway
variables yourself; do not paste secrets anywhere except this file. If the repository is private, use a GitHub token or a deploy key to clone.

## 7. Start it
```
docker compose up -d --build
docker compose ps
docker compose logs -f tendai      # Ctrl+C to leave; look for "Application startup complete"
```
The first build takes several minutes. Then open `https://your-domain/api/health`: it should say ok.

## 8. Test that the portals can be read (the point of this exercise)
```
docker compose exec tendai python -m tender_digest.coverage --only delhi,central,up --no-save
```
- **Delhi and Central read fine:** carry on to step 9.
- **"Refuses this server" or a reset again:** an Indian data-centre address is not enough. Options: set `PORTAL_PROXY` to an Indian proxy,
  or run the app on a machine with an ordinary Indian broadband connection (an office PC or a small always-on box).
- MahaTenders will still say it needs a captcha. That is the portal, not the server.

## 9. Move your data from Railway
1. On the old site: **Settings > Backup > Download backup** (a zip). Do this just before switching, so nothing is lost.
2. Copy it to the server (from your computer): `scp -i path/to/key backup.zip ubuntu@PUBLIC_IP:~/`
3. Restore into the data volume:
```
cd ~/Contractors-Tendor/deploy/oracle
docker compose stop tendai
docker compose run --rm --no-deps -v $HOME/backup.zip:/backup.zip tendai python -m tender_digest.backup restore /backup.zip --target-dir /data --force
docker compose up -d
```
4. Log in and check that your tenders, bids and settings are there.
5. If you use off-site backups, set the same `BACKUP_S3_*` values in `.env` (then `docker compose up -d` again).
6. Switch DNS for your real domain to the new IP, wait a few minutes, and turn the Railway service off only after everything works.

## 10. Keep it healthy
- **Update to a new version:** `cd ~/Contractors-Tendor && git pull && cd deploy/oracle && docker compose up -d --build`
- **After a reboot:** everything restarts by itself (`restart: unless-stopped`).
- **Backups:** the app copies its databases daily into the volume, which does not protect against losing the VM. Use Settings > Backup > off-site copy
  (S3 or Cloudflare R2), and download a zip now and then.
- **Free-tier rules:** Oracle may reclaim a free VM that sits almost idle for a week. The daily collection normally counts as activity, but keep the off-site backup on anyway.
- **Security:** keep the SSH key private, keep `.env` private (`chmod 600`), and run `sudo apt-get update && sudo apt-get upgrade` once a month.
