# Hosting PokerLab for $0 with Azure for Students

For a full-time university student aged 18 or over. Azure for Students gives $100 of
credit for 12 months **without a credit card**, renewable each year while you are a
student. When the credit is used up, the subscription is disabled. With no payment method
on file there is nothing to charge.

**Never choose "Upgrade" or "Pay-As-You-Go", and never add a card.** That is the one step
that makes charges possible.

PokerLab runs unchanged: the same Docker stack and the same script as in
[`operations.md`](operations.md). Terms and prices were read on 2026-12-25/26 (prices for
the East US 2 region; others differ a little). **These Azure steps have not been run yet**;
the PokerLab part was rehearsed in a virtual machine with 1 GB of memory (below).

## What it costs, in credit

| Per month | VM hours free | VM hours not free |
|---|---|---|
| `B2ats_v2` server: 2 vCPU (x86), 1 GB | $0 | $6.86 |
| Public IPv4 address | $3.65 | $3.65 |
| 32 GB Standard SSD | $2.40 | $2.40 |
| **Total** (plus cents for disk operations) | **about $6** | **about $13** |
| **$100 lasts** | **the full 12 months** | **about 7½ months** |

The first column applies for the first 12 months: Azure for Students lists 750 free hours a
month of this size, enough for one server running all the time, for people who never had an
Azure account before. After a renewal expect the second column. To stretch it then, stop
the server when it is not needed (`az vm deallocate`, about $6 a month) or delete it and
keep the backups ($0). Outbound traffic is free up to 100 GB a month.

## 1. Before creating anything

1. Sign up at <https://azure.microsoft.com/free/students> with your university email. If a
   page asks for a card, you are in the wrong offer: stop.
2. In the portal, **Cost Management → Budgets**, create a $100 yearly budget with email
   alerts at 50% and 80%.
3. On your own computer, make a key if you have none, and print the public half:
   ```sh
   [ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519
   cat ~/.ssh/id_ed25519.pub
   ```

## 2. Create the server

Open **Cloud Shell** in the portal (the `>_` icon), choose **Bash** and **No storage
account required**. Student subscriptions may use only about five regions, which differ
from person to person. Show yours:

```sh
az policy assignment list --query "[].parameters" -o json    # look for the list of locations
```

Then see which of them offer the free size (put in your own five). A region that prints no
row does not offer it to you:

```sh
for r in eastus2 centralus canadacentral; do
  echo "== $r"
  az vm list-skus -l $r --size Standard_B2ats_v2 --resource-type virtualMachines -o table
  az vm list-usage -l $r -o table | grep -iE "basv2|Total Regional vCPUs"   # limit must be 2 or more
done
```

Create it. `NAME` becomes part of the address, so choose something you like and that is
not taken:

```sh
REGION=eastus2
NAME=pokerlab-demo
KEY='ssh-ed25519 AAAA... you@computer'      # the line printed in step 1

az group create -n pokerlab -l $REGION
az vm create -g pokerlab -n pokerlab -l $REGION \
  --size Standard_B2ats_v2 --image Ubuntu2404 \
  --os-disk-size-gb 32 --storage-sku StandardSSD_LRS \
  --public-ip-sku Standard --public-ip-address-dns-name $NAME \
  --admin-username azureuser --ssh-key-values "$KEY" --nsg-rule SSH
az vm open-port -g pokerlab -n pokerlab --port 80,443 --priority 900
echo "https://$NAME.$REGION.cloudapp.azure.com"
```

That address is free and stays the same as long as the server exists. If every region
refuses the size, try `Standard_B1s` (one slower vCPU, also listed as free, being retired).
Do not take a larger size: 4 GB costs about $33 a month, three months of credit.

## 3. Prepare it (1 GB of memory needs swap)

From your computer: `ssh azureuser@NAME.REGION.cloudapp.azure.com`, then:

```sh
sudo -i
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

Still as root, run the block in [`operations.md`, section 2](operations.md#2-create-the-server).

## 4. Deploy, password-protected

```sh
su - pokerlab
git clone https://github.com/willwang0928/PokerLab.git && cd PokerLab
./deploy/pokerlab.sh init NAME.REGION.cloudapp.azure.com    # shows the password once
echo 'POKERLAB_MEM_LIMIT=600m' >> deploy/pokerlab.env
./deploy/pokerlab.sh deploy
./deploy/pokerlab.sh check                                  # "ok"
```

If no certificate can be obtained for the Azure name, set `POKERLAB_DOMAIN` in
`deploy/pokerlab.env` to the `sslip.io` name of the server's IP address and deploy again.

Then continue with `operations.md`: the staging checklist (section 5) and monitoring
(section 7; healthchecks.io's free plan needs only an email address). The Azure name is
stable, so a bought domain is not needed for going public.

## 5. Keep a copy of the backups

When the credit ends, the server stops and its disk becomes hard to reach, so keep the
backups on your own computer. No further account is needed. Run this there, weekly and
before the credit or the 12 months run out:

```sh
mkdir -p ~/pokerlab-backups
ssh azureuser@NAME.REGION.cloudapp.azure.com \
  'sudo docker exec pokerlab-backup-1 tar -C /backups -cf - .' | tar -xf - -C ~/pokerlab-backups
```

A backup restores on any other server (`operations.md`, section 9).

## 6. Check the bill, and stop

After two or three days open **Cost Management → Cost analysis**. The virtual machine line
should be $0 and the total about $0.20 a day. If it is about $0.45, the free hours do not
apply to you, and the second column above does.

```sh
az vm deallocate -g pokerlab -n pokerlab    # pause; "az vm start" resumes
az group delete -n pokerlab                 # delete everything, disk included
```

## Performance to expect

This size is *burstable*: it earns CPU credit while idle and spends it when busy. One
credit is one vCPU working for a minute. It earns 24 an hour and stores up to 576.

* Ordinary play and a few Lab experiments a day run at full speed. A 10-minute experiment
  costs about 10 credits, earned back in 25 minutes.
* With no credit left, the server falls to 20% per vCPU, together 40% of one core, until it
  has earned more. From a full store that takes about 16 hours of continuous Lab work.

**Rehearsed** on 2026-12-26 in a virtual machine with 1 GB of memory and 2 GB of swap:
building and deploying took 131 s, all sign-in checks passed, and the three containers used
under 100 MB together. With the app then held to 40% of one core (the worst case above):

| Simulated players | Playing, median / 95th percentile | Coach, median / 95th percentile |
|---|---|---|
| 1, thinking 4 s per decision | 34 ms / 0.5 s | 1.7 s / 7.6 s |
| 1, with a Lab experiment running | 70 ms / 2.4 s | 4.5 s / 15 s |
| 2 fast players, 1 s per decision, with other requests | 0.2 s / 1.9 s | 6.8 s / 42 s |

These are single one-minute runs with a handful of hands each, on a laptop: an indication
of "slow but usable", not a capacity figure for Azure.

## Sources

[Azure for Students](https://azure.microsoft.com/en-us/free/students/) ·
[offer terms](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/) ·
[renewal](https://learn.microsoft.com/en-us/azure/education-hub/about-azure-for-students) ·
[size and CPU credits](https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/general-purpose/basv2-series) ·
[bandwidth](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) ·
[public addresses](https://learn.microsoft.com/en-us/azure/virtual-network/ip-services/public-ip-addresses) ·
[region and size limits (forum)](https://learn.microsoft.com/en-us/answers/questions/5891140/) ·
prices from the [Azure Retail Prices API](https://prices.azure.com/api/retail/prices)
