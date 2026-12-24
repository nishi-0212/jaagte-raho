# Put it online for free

This uses two free plans: [Render](https://render.com) runs the app and Redis, and
[Neon](https://neon.com) keeps the Postgres history. You can sign in to both with GitHub.
Neither asked for a card when this was written (December 2026). Check before you sign up,
and choose the **Free** plan if asked.

1. Put this project in a GitHub repository.
2. In Neon, create a project and copy its connection string (it starts with `postgresql://`).
3. In Render, choose **New > Blueprint** and pick the repository. It reads `render.yaml`.
   When it asks for `DATABASE_URL`, paste the string from Neon.
4. When it is live, open the service's **Environment** page to see the `ADMIN_TOKEN` Render
   made for you. Use it to sign in at `/admin` and add your own sites.

If you copied this project, change `REPO_URL` in `render.yaml` to your own repository. It is
the "Code" link on the page.

Keep the connection string and the token out of the repository.

Pushing to `main` updates the live site by itself. New settings in `render.yaml` are picked up
when Render syncs the blueprint.

## What free means here

- **It sleeps.** Render stops a free service after 15 minutes without visitors. The next
  visitor waits about a minute while it starts. Nothing is checked while it sleeps, and that
  time counts neither for nor against uptime.
- **Do not keep it awake with a pinger**, and do not add its own address as a site. Neon's
  free plan covers about 400 hours a month, and a month has about 730, so it would stop
  part way through the month.
- Redis is emptied on restart. That is fine: the schedule is rebuilt from Postgres.

For a watchman that never sleeps, use `docker compose` on a machine that is always on.
