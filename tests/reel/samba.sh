#!/bin/sh
# Un vrai domaine Active Directory (contrôleur Samba) dans un conteneur Debian jetable.
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq --no-install-recommends samba-ad-dc samba-ad-provision samba-dsdb-modules samba-vfs-modules winbind ldb-tools >/dev/null
rm -f /etc/samba/smb.conf
mkdir -p /tls && cp /essai/tls/* /tls/ && chmod 600 /tls/cle.pem
samba-tool domain provision --realm=ESSAI.TEST --domain=ESSAI --server-role=dc --dns-backend=SAMBA_INTERNAL --adminpass='Administrateur-jetable-1' \
  --option="tls enabled = yes" --option="tls certfile = /tls/cert.pem" --option="tls keyfile = /tls/cle.pem" --option="tls cafile = /tls/ca.pem" >/tmp/prov 2>&1 || { cat /tmp/prov; exit 1; }
samba-tool domain passwordsettings set --account-lockout-threshold=3 --min-pwd-age=0 >/dev/null
P="Motdepasse d'annuaire 1"
samba-tool user create lecteur 'Lecteur-jetable-1' >/dev/null
samba-tool user create zoe "$P" --given-name=Zoé --surname=Lefèvre --mail-address=zoe@essai.test >/dev/null
samba-tool user create yves "$P" --given-name=Yves --surname=Petit >/dev/null
samba-tool user create nina "$P" --must-change-at-next-login >/dev/null
samba-tool user create omar "$P" >/dev/null
samba-tool group add "Ingénieurs" >/dev/null
samba-tool group add "Technique" >/dev/null
samba-tool group addmembers "Ingénieurs" zoe >/dev/null
samba-tool group addmembers "Technique" "Ingénieurs" >/dev/null
samba -D
i=0; until ldbsearch -H ldap://127.0.0.1 -U 'Administrator%Administrateur-jetable-1' -s base dn >/tmp/essai 2>&1; do
  i=$((i+1)); [ $i -lt 40 ] || { cat /tmp/essai; exit 1; }; sleep 1; done
echo "ANNUAIRE PRET"
exec sleep infinity
