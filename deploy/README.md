# Put Solewise online (AWS free plan)

After this, the shop, the admin site and the automatic messages run with your PC off.

| Site | Address | Who can open it |
|---|---|---|
| Shop | `https://YOUR-NAME.duckdns.org/` | Anyone with the link |
| Admin | `https://YOUR-NAME.duckdns.org:8443/` | User `admin` and your password |

The customers and purchases are made up and checkout is simulated. Do not put real customer data on it. AWS screens change over time, so a button may be named a little differently.

**Cost:** new accounts on the **Free plan** get USD 100 in credits (up to 100 more for starter tasks) for six months. By a rough estimate this server uses about USD 13 a month, including its public address and disk. On the Free plan the account closes when the six months or the credits end. **Do not upgrade to the Paid plan** if you want to avoid charges.

## 1. Create the AWS account (you)

Go to https://aws.amazon.com/free and sign up, choosing the **Free plan**. You enter your own details and card, and keep the password to yourself. An account that has used AWS before does not get the credits.

## 2. Create the server

In the AWS console, set the region (top right) to **Asia Pacific (Mumbai)**, then open **EC2 → Launch instance**:

- Name: `shopwise`
- Image: **Ubuntu Server 24.04 LTS** (64-bit x86)
- Instance type: **t3.micro** (marked Free tier eligible)
- Key pair: **Create new key pair**, type RSA, format `.pem`; it downloads to your PC
- Network settings: allow **SSH from My IP**, **HTTPS from the internet** and **HTTP from the internet**
- Storage: 20 GB

Press **Launch instance**. Then open the instance's **Security** tab, click its security group and **Edit inbound rules → Add rule**: Custom TCP, port `8443`, source `0.0.0.0/0`. Save.

Note the instance's **Public IPv4 address**.

## 3. Get a free web address name

Go to https://www.duckdns.org, sign in, create a name (for example `solewise-yourname`) and set its **current ip** to your server's Public IPv4 address. If that site is unavailable, any domain name you control that points to this address will work.

The address changes if you **stop and start** the server (a reboot keeps it). If it changes, update it on DuckDNS.

## 4. Upload and install (PowerShell on your PC)

Replace `YOUR-NAME`, and the key file name with the one you downloaded.

```powershell
cd "path\to\the\project"
```

```powershell
python deploy/make_package.py
```

```powershell
scp -i "$HOME\Downloads\YOUR-KEY.pem" deploy\shopwise-package.zip ubuntu@YOUR-NAME.duckdns.org:
```

```powershell
ssh -i "$HOME\Downloads\YOUR-KEY.pem" ubuntu@YOUR-NAME.duckdns.org
```

If Windows says the key file is unprotected, run this and try again:

```powershell
icacls "$HOME\Downloads\YOUR-KEY.pem" /inheritance:r /grant:r "$($env:USERNAME):(R)"
```

You are now typing on the server. Run these one at a time:

```
sudo apt-get update && sudo apt-get install -y unzip
unzip -o shopwise-package.zip
cd shopwise
sudo bash deploy/setup.sh YOUR-NAME.duckdns.org
```

The script asks you to choose the admin password. It takes a few minutes.

## 5. Check it

1. Open both addresses.
2. Shut down your PC and open the shop on your phone.
3. After a message time (10 am, 11 am, 2 pm, 6 pm or 7 pm, Indian time), open **Campaigns** and check that messages went out.

## Looking after it

- **Credits:** check **Billing and Cost Management** now and then, and set a budget alert.
- **Finished with it:** **terminate** the instance (stopping alone keeps the disk, which still uses credits).
- **SSH stops working from a new network:** edit the security group's SSH rule and choose **My IP** again.
- **Problems:** on the server, `sudo systemctl status shopwise caddy`, or `sudo journalctl -u shopwise -n 50`.
- **Updating:** build the package again, upload it, and repeat the last four server commands. Shop activity is kept; you choose the password again.
- Notifications older than 14 days, and all but the latest 1,000 activity records and 500 orders, are removed.
