#!/bin/sh
# Un vrai OpenLDAP dans un conteneur Debian jetable : TLS obligatoire, memberOf tenu par l'annuaire, comptes verrouillables.
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq --no-install-recommends slapd ldap-utils >/dev/null
mkdir -p /base /run/slapd /tls
cp /essai/tls/* /tls/ && chown -R openldap:openldap /base /run/slapd /tls && chmod 600 /tls/cle.pem
cat > /base.conf <<'C'
include /etc/ldap/schema/core.schema
include /etc/ldap/schema/cosine.schema
include /etc/ldap/schema/inetorgperson.schema
pidfile /run/slapd/slapd.pid
modulepath /usr/lib/ldap
moduleload back_mdb
moduleload memberof
moduleload ppolicy
TLSCertificateFile /tls/cert.pem
TLSCertificateKeyFile /tls/cle.pem
localSSF 256
security simple_bind=128
disallow bind_anon
database mdb
suffix "dc=essai,dc=test"
rootdn "cn=racine,dc=essai,dc=test"
rootpw racine-jetable
directory /base
index objectClass,uid,entryUUID eq
overlay memberof
overlay ppolicy
ppolicy_default "cn=regle,dc=essai,dc=test"
access to attrs=userPassword by anonymous auth by * none
access to * by users read by * none
C
slapd -f /base.conf -u openldap -g openldap -h "ldap:/// ldaps:/// ldapi:///"
i=0; until ldapadd -x -H ldapi:/// -D cn=racine,dc=essai,dc=test -w racine-jetable -f /essai/annuaire.ldif >/tmp/ajout 2>&1; do
  i=$((i+1)); [ $i -lt 10 ] || { cat /tmp/ajout; exit 1; }; sleep 1; done
echo "ANNUAIRE PRET"
exec sleep infinity
