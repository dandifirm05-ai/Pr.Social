            "encrypted_sessionid": encrypted_sess,
        },
    )
    if not saved.ok:
        saved.raise_for_status()
    return True, f"Akun @{username} berhasil dihubungkan!"


@app.route("/auth/instagram", methods=["GET", "POST"])
def instagram_oauth_start():
    if not current_user():
        return redirect(url_for("login"))

    if request.method == "GET":
        return redirect("https://instagram.com")

    raw_sessionid = request.form.get("sessionid", "")
    manual_username = request.form.get("instagram_username", "")
    ok, msg = save_instagram_session(current_user()["id"], raw_sessionid, manual_username)
    flash(msg)
    return redirect(url_for("instagram"))



# ==================================================
# APPLICATION ENTRY POINT
# ==================================================

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
    )
