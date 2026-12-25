# Where "Send feedback" goes

`Code.gs` is a small Google Apps Script. It runs in the owner's Google account for free, receives what the app sends and
emails it to that account: the message, a short summary, and the results as a file. A personal account can send
[100 emails a day](https://developers.google.com/apps-script/guides/services/quotas). After that, players are asked to try tomorrow.

## Set it up once

1. Open <https://script.google.com/home/projects/create>, signed in to the account that should get the emails.
2. Replace everything in the editor with `Code.gs`, and save.
3. Pick `test` in the function list, press **Run**, and allow it. Tick every permission box. Google may warn that it has not verified the app: it is your
   own script, so choose Advanced and go on. An email that says "It works!" should arrive.
4. **Deploy > New deployment**, type **Web app**. Execute as **Me**, access **Anyone**. Deploy, and copy the address that
   ends in `/exec`.
5. Save the address as the repository secret `FEEDBACK_URL` (Settings > Secrets and variables > Actions). The next Android
   build uses it as `EXPO_PUBLIC_FEEDBACK_URL`.

After changing the script, use **Deploy > Manage deployments > Edit > New version**, so the address stays the same.

A build without the address opens the phone's share screen instead. Anyone who takes the app apart can find the address. The
worst they can do is send you emails: to stop that, archive the deployment and make a new one.
