"""Content machine (Sprints 7-8): topics, competitor watch, scripts, videos, written posts,
composer + scheduling with one-tap approval, results and the pause-the-loop rules.

Every function is client-scoped. Nothing is ever posted without a human approval, and an item is
only ``sent`` when Postiz confirms it with a live URL. Practice Mode works with no keys.

Entry points:

* ``topics.rank_topics`` / ``topics.pick_topics``
* ``competitors.run_competitor_watch`` / ``competitors.add_manual_videos``
* ``scripts.write_script``
* ``video.make_video``
* ``posts.build_written_post``
* ``composer.save_draft`` / ``composer.schedule_post`` / ``composer.approve_and_publish``
* ``results.run_results_reader``
* ``scheduled.run_content_tick``
"""
