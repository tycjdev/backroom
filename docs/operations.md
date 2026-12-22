# Backups and upgrades

Everything Backroom knows lives in one Postgres database, attachments included. Back that up and you've backed up Backroom.

## Nightly backups

```sh
./deploy/backup.sh
# Saved backups/backroom-20270105-020000.dump (4.2M)
```

The script dumps the database, reads the dump back to make sure it's usable, and deletes backups older than 14 days. Two settings change where and how long:

```sh
BACKUP_DIR=/srv/backroom-backups KEEP_DAYS=30 ./deploy/backup.sh
```

Run it from cron in the folder with `docker-compose.yml`:

```cron
0 2 * * *  cd /opt/backroom && ./deploy/backup.sh >> /var/log/backroom-backup.log 2>&1
```

Then copy the backups somewhere else, such as another server or object storage. A backup on the same disk is lost with the disk.

## Restoring

```sh
./deploy/restore.sh backups/backroom-20270105-020000.dump
```

It asks you to type `RESTORE`, stops Backroom, replaces the database with the backup, and starts Backroom again. A backup from an older version is upgraded as Backroom starts. Restore into a spare machine every few months to prove your backups work: a backup you've never restored is a guess.

## Upgrading

Read the release notes, take a backup, then:

```sh
git pull
docker compose up -d --build
```

The web service applies the database changes before it accepts requests, and the worker waits for it. Version 1.0 was tested by upgrading a 0.4 install with data in it. Going back to an older version needs the backup you took first.

## Health and logs

- `GET /health` answers `{"status": "ok", "version": "1.0.0"}` when Backroom and its database are up. Point your monitoring at it.
- `docker compose logs -f web worker` shows requests and background jobs as JSON lines.
- The worker runs the SLA checks every 5 minutes, the mailbox check every minute and the renewal alerts each morning. A job that fails is retried with a growing delay and logged.
