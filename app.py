from flask import (Flask, render_template, make_response, url_for, request,
                   redirect, flash, session, send_from_directory, Response, abort)
app = Flask(__name__)

import os
import cs304dbi as dbi
import pymysql
import secrets

from pwd_context import hash_password, verify_password
from werkzeug.utils import secure_filename
#helper functions
import query


# we need a secret_key to use flash() and sessions
app.secret_key = secrets.token_hex()

# This gets us better error messages for certain common request errors
app.config['TRAP_BAD_REQUEST_ERRORS'] = True

#photo uploads for posts (photos are stored in the picfile table, not on disk)
app.config['MAX_CONTENT_LENGTH']=5 * 1024 * 1024

CATEGORIES = query.CATEGORIES
ACTIVE_STATUSES = query.ACTIVE_STATUSES


dbi.conf('fahama_db')
# Our Thread safety analysis
# Globals: CATEGORIES, ACTIVE_STATUSES, ALLOWED_PHOTO_EXTENSIONS and
#   PHOTO_MIMETYPES are only read, never changed after startup and
#   app.secret_key is set once before any request. So no locks are needed!
# Connections: every request opens its own connection with
#   "with dbi.connect() as conn" so requests never share one and
#  connection specific values like lastrowid are correct.
# Races and their handling:
#   -register:the UNIQUE username key rejects a duplicate + we catch
#     the IntegrityError instead of checking first.
#   -make_request:two clicks at once can't make two rows because of
#     UNIQUE(pid, uid) on interests plus ON DUPLICATE KEY UPDATE.
#   -save_post:INSERT IGNORE with UNIQUE(uid, pid) on saved_posts.
#   -accept_interest:two owners' tabs (or an accept and a cancel) at the
#     same moment could both pass the "still Available/Pending" check.
#     claim_post and accept_request do the check inside the UPDATE
#     (WHERE status=...), which mysql runs atomically and we roll back
#     if either one finds the row already changed. So only one request
#     per donate post can be Accepted.
#   -comments, messages, notifications only insert new rows, so
#     there is nothing to race on.

@app.route('/')
def index():
    '''Displays the login page or redirects logged-in users to Home'''
    #making sure log-ined users are sent to home
    if session.get('uid'):
        return redirect(url_for('home'))
    return render_template('main.html', page_title='Main Page')


@app.route('/register/', methods=["POST"])
def register():
    """Register a new user."""
    username = request.form.get('username', '').strip()
    passwd1 = request.form.get('password1', '')
    passwd2 = request.form.get('password2', '')
    if not username.endswith('@wellesley.edu'):
        flash('You must register with your Wellesley email')
        return redirect(url_for('index'))
    username = username.split('@')[0]  #Extract the part before '@'
    if not username or len(username) > 20:
        flash('Username is required (max 20 characters).')
        return redirect(url_for('index'))
    if not passwd1:
        flash('Password is required.')
        return redirect(url_for('index'))
    if not passwd2:
        flash('Please confirm your password.')
        return redirect(url_for('index'))
    if passwd1 != passwd2:
        flash('Passwords do not match.')
        return redirect(url_for('index'))
    if len(passwd1) < 8:
        flash('Password must be at least 8 characters long.')
        return redirect(url_for('index'))
    hashed = hash_password(passwd1)
    with dbi.connect() as conn:
        with dbi.cursor(conn) as curs:
            try:
                curs.execute('''INSERT INTO users(uid,username,password_hash)
                                VALUES(null,%s,%s)''',
                                [username, hashed])
                conn.commit()
            except pymysql.IntegrityError:
                #has to make sure the raw error doesn't show
                flash('That username is taken. Please choose another one.')
                return redirect(url_for('index'))
            uid = curs.lastrowid
            session.clear()
            session['username'] = username
            session['uid'] = uid
            session['logged_in'] = True
            flash("Account created successfully.")
            return redirect(url_for('home'))

@app.route('/login/', methods=["POST"])
def login():
    """Authenticates a user and stores their information in the session."""
    email = request.form.get('username', '').strip()
    passwd = request.form.get('password', '')
    if not email.endswith('@wellesley.edu'):
        flash('Please log in with your Wellesley email')
        return redirect(url_for('index'))
    username = email.split('@')[0]  # stored username is the part before '@'
    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('''SELECT uid,password_hash
                            FROM users
                            WHERE username = %s''',
                            [username])
            row = curs.fetchone()
            if row is None:
                # Same response as wrong password,
                # so no information about what went wrong
                flash('login incorrect. Try again or register')
                return redirect( url_for('index'))
            stored = row['password_hash']
            okay, new_hash = verify_password(passwd, stored)
            if okay:
                flash('successfully logged in as '+username)
                session['username'] = username
                session['uid'] = row['uid']
                session['logged_in'] = True
                if new_hash is not None:
                    curs.execute('''update users set password_hash = %s where uid = %s''',
                                 [new_hash, row['uid']])
                    conn.commit()
                # all done; go to the user's home page
                return redirect(url_for('home'))
            else:
                flash('login incorrect. Try again or register')
                return redirect( url_for('index'))

@app.route('/home/')
def home():
    '''search and filter functionality for the home page'''
    filters= {
        'keyword': request.args.get('keyword', '').strip(), #our search term
        'post_type': request.args.get('post_type', ''),
        'categories': request.args.getlist('category'),
        'statuses': request.args.getlist('status'),
        'sort': request.args.get('sort', 'newest'),
    }
    with dbi.connect() as conn:
        posts= query.get_all_active_posts(conn, **filters)
    #making this true if the user used search or filter so the "clear" button shows up
    filtering= bool(filters['keyword'] or filters['post_type']
                     or filters['categories'] or filters['statuses'])
    return render_template('home.html', page_title='Home Page',
                       posts=posts, filters=filters,
                       filtering=filtering, categories=CATEGORIES,
                       active_statuses=ACTIVE_STATUSES)

@app.route('/user/<username>')
def user(username=None):
    # don't trust the URL; it's only there for decoration
    # it could just as easily be omitted
    if 'username' in session:
        username = session['username']
        uid = session['uid']
        return redirect(url_for('home'))
    else:
        flash('you are not logged in. Please login or join')
        return redirect( url_for('index') )

@app.route('/logout/', methods=['POST'])
def logout():
    """Logs out the current user by clearing their session."""
    if 'username' in session:
        username = session['username']
        session.clear()         # this pops all values
        flash('You are logged out')
        return redirect(url_for('index'))
    else:
        flash('you are not logged in. Please login or join')
        return redirect( url_for('index') )

@app.route('/post/<int:pid>/make_request/', methods=['POST'])
def make_request(pid):
    '''Handles a user making a request or offer on a post. Validates the request and updates the database accordingly.'''
    sid = session.get('uid')
    if not sid:
        flash('Please login first')
        return redirect(url_for('index'))

    #get the details of the post they are trying to make a request on
    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)
        if post is None:
            flash("Post doesn't exist")
            return redirect(url_for('index'))
        if post['uid'] == sid:
            flash("You can't request to your own post")
        elif post['status'] not in ('Available', 'Open'):
            flash('This post is not available')
        else:
            existing = query.get_interest_bypid(conn, pid, sid)
            if existing and existing['status'] in ('Pending', 'Accepted'):
                flash('You already have an active request or offer.')
            else:
                query.add_request(conn, sid, pid, 'Pending')
                request_id = query.get_interest_bypid(conn, pid, sid)['iid']
                notif_type = 'NewRequest' if post['post_type'] == 'Donate' else 'NewOffer'
                query.update_notification(conn, recipient_uid=post['uid'], actor_uid=sid,
                                          pid=post['pid'], iid=request_id, type=notif_type)
                flash('Request or offer sent.')
        return redirect(url_for('post_detail', pid=pid))

@app.route('/post/<int:pid>/cancel/', methods=['POST'])
def cancel_request(pid):
    '''Handles a user canceling their request or offer on a post. Validates the cancellation and updates the database accordingly.'''
    uid = session.get('uid')
    if not uid:
        flash('please login first')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)
        if post is None:
            flash("Post doesn't exist")
            return redirect(url_for('index'))
        #user trying to cancel request on their own post
        if post['uid'] == uid:
            flash("You can't cancel request to your own post")
            return redirect(url_for('index'))
        interest = query.get_interest_bypid(conn, pid, uid)

        #if request hasn't been made or request was not in pending or accepted
        if interest is None or interest['status'] not in ('Pending', 'Accepted'):
            flash("You have not made a request")
            return redirect(url_for('post_detail', pid=pid))
        #someone else is trying to cancel a request
        if interest['uid']!=uid:
            flash("You cannot cancel someone else's request")
            return redirect(url_for('post_detail', pid=pid))
        #withdraw interest
        if interest['status'] == 'Accepted' and post['status'] == 'Claimed':
            query.change_post_status(conn, pid, 'Available')
        query.withdraw_interest(conn, interest['iid'])
        query.update_notification(conn, recipient_uid=post['uid'],
                                    actor_uid=uid, pid=post['pid'],iid=interest['iid'], type='Withdrawn')
        conn.commit()
        flash("Your request was withdrawn")
        return redirect(url_for('post_detail', pid=pid))

@app.route('/profile/interest_list/<int:iid>/accept', methods=['POST'])
def accept_interest(iid):
    '''Handles a user accepting a request or offer on their post. Validates the acceptance and updates the database accordingly.'''
    username = session.get('username')
    uid = session.get('uid')
    if not username:
        flash('Please log in')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        interest = query.get_interest_byiid(conn, iid)
        if not interest:
            flash("This request doesn't exist")
            return redirect(url_for('profile', username=username))
        if interest['status']!='Pending':
            flash('you cannot accept this interest')
            return redirect(url_for('profile', username=username))
        post = query.get_post_details(conn, interest['pid'])
        #someone else is trying to accept a request
        if post is None or post['uid']!=uid:
            flash("You cannot accept interest on someone else's post")
            return redirect(url_for('post_detail', pid=interest['pid']))
        elif post['status'] not in ('Available', 'Open'):
            flash('This item is already filled')
            return redirect(url_for('profile', username=username))
        else:
            #only donate posts become claimed;request posts stay open
            #until the requester marks them fulfilled
            #claim_post and accept_request each check-and-change in one
            #UPDATE, so if another accept or a cancel happened at the same
            #moment one of them returns False and we undo everything
            claimed = (post['post_type'] != 'Donate'
                       or query.claim_post(conn, interest['pid']))
            # mark the interest Accepted. accept_retquest returns False if it is no
            # longer Pending (e.g. the requester just cancelled it)
            if not (claimed and query.accept_request(conn, iid)):
                # one of the two steps failed. nothing is saved until
                # conn.commit(), so rollback() throws away every change made
                # on this connection since the last commit. this matters when
                # 'claimed' step succeeded but accepting the interest failed:
                # without rollback the post would be Claimed with nobody actually accepted.
                conn.rollback()
                flash('This request can no longer be accepted.')
                return redirect(url_for('profile', username=username))
            # both steps worked: tell the requester they were accepted
            flash('Accepted the interest')
            query.update_notification(conn, recipient_uid=interest['uid'],
                                    actor_uid=uid, pid=post['pid'],iid=iid, type='Accepted')
            # save the claim, the acceptance and the notification together,
            # so the database never ends up with only some of them
            conn.commit()
        return redirect(url_for('profile', username=username))

@app.route('/profile/interest_list/<int:iid>/decline', methods=['POST'])
def decline_interest(iid):
    '''Handles a user declining a request or offer on their post. Validates the decline and updates the database accordingly.'''
    username = session.get('username')
    uid = session.get('uid')
    if not username:
        flash('please log in first')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        interest = query.get_interest_byiid(conn, iid)
        if not interest:
            flash("This request doesn't exist")
            return redirect(url_for('profile', username=username))
        post = query.get_post_details(conn, interest['pid'])
        #someone else is trying to accept a request
        if post is None or post['uid']!=uid:
            flash("You cannot decline interest on someone else's post")
            return redirect(url_for('profile', username = username))
        if interest['status'] != 'Pending':
            flash('This interest cannot be declined.')
            return redirect(url_for('profile', username=username))

        query.decline_request(conn, iid)
        query.update_notification(conn, recipient_uid=interest['uid'],
                                    actor_uid=uid, pid=post['pid'],iid=iid, type='Declined')
        flash('Interest declined.')
        return redirect(url_for('profile', username=username))

# -----notification------
@app.route('/notifications/')
def notification():
    '''Displays the logged-in user's notifications, including incoming and outgoing interests.'''
    uid = session.get('uid')
    if not uid:
        flash('Please log in first.')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        incoming_interest = query.get_interest_on_my_post(conn, uid)
        outgoing_interest = query.get_my_interests(conn, uid)
        notifications = query.get_notification(conn, uid)
    return render_template('notification.html',
                           incoming=incoming_interest, outgoing=outgoing_interest,
                           notifications=notifications, page_title='Notifications')

@app.route('/mark_read/<nid>', methods=['POST'])
def change_notification_status(nid):
    '''Toggles the read/unread status of a notification. If the notification is currently unread, it will be marked as read, and vice versa.'''
    username = session.get('username')
    uid = session.get('uid')
    if not username:
        flash('please log in first')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        notification = query.get_notification_status_bynid(conn, nid, uid)
        if notification is None:
            flash("You are not authorized to modify this notification")
            return redirect(url_for('notification', username=username))
        cur_status = notification['is_read']
        if cur_status == 0:
            query.change_read_status(conn, nid, 1, uid)
        if cur_status == 1:
            query.change_read_status(conn, nid, 0, uid)

    return redirect(url_for('notification', username=username))

@app.route('/profile/<username>')
def profile(username):
    """Displays the user's active, archived, and saved posts, along with their requests and offers."""
    if 'username' not in session or session['username'] != username:
        flash('You are not authorized to view this profile.')
        return redirect(url_for('index'))
    uid = session['uid']

    # Fetch the user's donate and request posts from the database
    with dbi.connect() as conn:
        active_posts = query.get_active_posts(conn, uid)
        archived_posts = query.get_archived_posts(conn, uid)
        saved_posts = query.get_saved_posts(conn, uid)
        interests = query.get_interest_on_my_post(conn, uid)
        my_interests = query.get_my_interests(conn, uid)

    return render_template('profile.html', page_title=f"{username}'s Profile",
                           active_posts=active_posts,
                           archived_posts=archived_posts,
                           saved_posts=saved_posts,
                           interests=interests,
                           my_interests=my_interests)

# Donate Listings & Request Posts Code
ALLOWED_PHOTO_EXTENSIONS = {'jpg', 'jpeg', 'png', 'gif', 'webp'}

@app.template_filter('category_labels')
def category_labels(category_set):
    """turning our db volumns to display labels"""
    return [CATEGORIES.get(c,c) for c in category_set.split(',') if c]


@app.errorhandler(413)
def photo_too_large(err):
    """flask calls this automatically when an upload is bigger than
    MAX_CONTENT_LENGTH we configed in the top of the app. Used by the create post and edit post
    forms and sends the user back to the page they were uploading from."""
    flash('That photo is too large (max 5 MB).')
    if request.endpoint in ('post', 'edit_post'):
        return redirect(url_for(request.endpoint, **request.view_args))
    return redirect(url_for('home'))


def photo_extension(file):
    """returns the photo's lowercase extension, or None if no file was chosen.
    raises ValueError if it isn't an allowed image type"""
    if file is None or file.filename=='':
        return None
    ext=file.filename.rsplit('.', 1)[-1].lower()
    if '.' not in file.filename or ext not in ALLOWED_PHOTO_EXTENSIONS:
        raise ValueError('Photo must be a JPG, PNG, GIF, or WEBP image.')
    return ext

#-----Comments-----
@app.route('/post/<int:pid>/comment/', methods=['POST'])
def add_comment(pid):
    """Adds a comment to a post, or a reply if the form sends a parent_cid back"""
    uid= session.get('uid')
    if not uid:
        flash('Please log in to comment.')
        return redirect(url_for('index'))

    comment= request.form.get('comment', '').strip()
    parent_cid= request.form.get('parent_cid')   #only sent by the reply forms

    if not comment or len(comment) > 250:
        flash('Comments must be 1 to 250 characters.')
        return redirect(url_for('post_detail', pid=pid) + '#comments')

    with dbi.connect() as conn:
        post= query.get_post_details(conn, pid)
        if post is None:
            flash("That post doesn't exist.")
            return redirect(url_for('home'))

        #archived posts are read only, so no new comments or replies
        if post['status'] in ('Completed', 'Fulfilled'):
            flash('This post is archived, so comments are closed.')
            return redirect(url_for('post_detail', pid=pid) + '#comments')

        if parent_cid:
            parent= query.get_comment(conn, parent_cid)
            #the comment being replied to must exist and be on this same post
            if parent is None or parent['pid'] != pid:
                flash("That comment doesn't exist.")
                return redirect(url_for('post_detail', pid=pid) + '#comments')
            #replies only go one level deep
            #is attached to the original top-level comment
            if parent['parent_cid'] is not None:
                parent_cid= parent['parent_cid']
            else:
                parent_cid= parent['cid']
        else:
            parent_cid= None

        cid = query.add_comment(conn, pid, uid, comment, parent_cid)

        # notify the right people about the new comment or reply
        if parent_cid is None:
            # tell the post owner
            if post['uid'] != uid:
                query.update_notification(conn, recipient_uid=post['uid'],
                                            actor_uid=uid, pid=pid, type='Comment', cid=cid)
        else:
            # tell the person replied to, then the post owner
            notified = {uid}                      # never notify yourself
            if parent['uid'] not in notified:
                query.update_notification(conn, recipient_uid=parent['uid'],
                                            actor_uid=uid, pid=pid, type='Reply', cid=cid)
                notified.add(parent['uid'])
            if post['uid'] not in notified:
                query.update_notification(conn, post['uid'], uid, pid, 'Comment', cid=cid)

    flash('Reply posted.' if parent_cid else 'Comment posted.')
    return redirect(url_for('post_detail', pid=pid) + '#comments')


PHOTO_MIMETYPES = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
                   'gif': 'image/gif', 'webp': 'image/webp'}


def save_photo(conn, pid, file, ext):
    """stores the photo's bytes in picfile under the name <pid>.<ext>"""
    filename=secure_filename(f'{pid}.{ext}')
    query.add_photo(conn, pid, filename, PHOTO_MIMETYPES[ext], file.read())


@app.route('/post/', methods=['GET', 'POST'])
def post():
    """page to create a donate or request post"""
    uid=session.get('uid')
    if not uid:
        flash('Please log in to create a post.')
        return redirect(url_for('index'))
    if request.method=='GET':
        return render_template('create_post.html', page_title='Create a Post',
                               categories=CATEGORIES, form={})
    form=request.form
    post_type=form.get('post_type') #getting whether its a donate or request
    title=form.get('title', '').strip()
    description=form.get('description', '').strip()
    categories=[c for c in form.getlist('category') if c in CATEGORIES]
    photo=request.files.get('photo')
    errors = [] #form validation errors
    if not title or len(title) > 100:
        errors.append('Item name is required (max 100 characters).')
    if not description or len(description) > 500:
        errors.append('Description is required (max 500 characters).')
    if not categories:
        errors.append('Choose at least one category.')
    if post_type == 'Donate' and (photo is None or photo.filename == ''):
        errors.append('Donate posts require a photo.')
    ext=None
    if not errors:
        try:
            ext=photo_extension(photo) #check the photo type before creating the post
        except ValueError as err:
            errors.append(str(err))
    if errors:
        for e in errors:
            flash(e)
        #we rerender the create post page so they can try again
        return render_template('create_post.html', page_title='Create a Post',
                               categories=CATEGORIES, form=form,
                               chosen=categories)
    with dbi.connect() as conn:
        pid=query.add_post(conn, uid, post_type, title, description, #now we add the post and it will return the pid
                       categories)
        if ext:
            save_photo(conn, pid, photo, ext) #photo is named after the pid, so it's saved after the post
    flash(f'Your {post_type.lower()} post was created!')
    return redirect(url_for('post_detail', pid=pid))


@app.route('/post/<int:pid>/')
def post_detail(pid):
    """shows a single post"""
    uid = session.get('uid')
    with dbi.connect() as conn:
        p = query.get_post_details(conn, pid)
        if p is None:
            flash("That post doesn't exist.")
            return redirect(url_for('index'))
        #archived posts (Completed/Fulfilled) are only visible to their owner
        if p['status'] in ('Completed', 'Fulfilled') and p['uid'] != uid:
            flash('That post is no longer available.')
            return redirect(url_for('index'))
        interest = query.get_interest_bypid(conn, pid, uid) if uid else None
        is_saved = query.is_saved_post(conn, uid, pid) if uid else False
        #everyone can read comments; only logged-in users can write them
        comments = query.get_comments(conn, pid)
    return render_template('post_detail.html', page_title=p['title'],
                           post=p, uid=uid, interest=interest, is_saved = is_saved, comments=comments)



@app.route('/post/<int:pid>/edit/', methods = ['GET', 'POST'])
def edit_post(pid):
    """Allows the owner to edit an Open Request post."""
    uid = session.get('uid')
    if not uid:
        flash('Please log in to edit your post.')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)

        if post is None:
            flash("That post doesn't exist.")
            return redirect(url_for('index'))

        if post['uid'] != uid:
            flash("You are not authorized to edit this post.")
            return redirect(url_for('index'))


        if post['status'] not in ('Open', 'Available'):
            flash('This post cannot be edited.')
            return redirect(url_for('post_detail', pid=pid))

        if request.method == 'GET':
            return render_template(
                'edit_post.html',
                page_title = 'Edit Post',
                post = post,
                categories = CATEGORIES,
                form = {},
                chosen = post['category'].split(','))

        #Get the submitted form values
        form = request.form
        title = form.get('title', '').strip()
        description = form.get('description', '').strip()
        categories = [c for c in form.getlist('category') if c in CATEGORIES]
        photo = request.files.get('photo')
        errors = []

        if not title or len(title) > 100:
            errors.append('Item name is required (max 100 characters).')

        if not description or len(description) > 500:
            errors.append('Description is required (max 500 characters).')

        if not categories:
            errors.append('Choose at least one category.')

       #photos are optional
        ext = None
        try:
            ext = photo_extension(photo)
        except ValueError as err:
            errors.append(str(err))

        if errors:
            for error in errors:
                flash(error)
            return render_template('edit_post.html', page_title = 'Edit Post',
            post = post, categories = CATEGORIES, form = form, chosen = categories)

        #Update the post's text info

        query.update_post(conn, pid, title, description, categories)

        #replace the photo only if new one is uploaded
        if ext:
            save_photo(conn, pid, photo, ext)
    flash('Your post has been updated.')
    return redirect(url_for('post_detail', pid = pid))

@app.route('/uploads/<filename>')
def uploaded_photo(filename):
    """sends a post's photo straight from the picfile table"""
    # we decided anyone can browse the home page and view posts, so their photos
    # are public too.
    # archived (Completed/Fulfilled) post pages are owner only, but
    # we don't treat item photos as private, so their photos stay public.
    with dbi.connect() as conn:
        row=query.get_photo(conn, filename)
    if row is None:
        abort(404)
    return Response(row['photo'], mimetype=row['mimetype'])

@app.route('/post/<int:pid>/fulfill/', methods = ['POST'])
def fulfill_post(pid):
    """Marks an Open Request post as Fulfilled and closes outstanding offers."""
    uid = session.get('uid')
    if not uid:
        flash('Please log in first.')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)
        if post is None:
            flash("This post doesn't exist")
            return redirect(url_for('profile', username=session['username']))
        if post['uid'] != uid:
            flash("You can't fulfill post that is not your own")
            return redirect(url_for('profile', username=session['username']))
        if post['status'] not in ('Available', 'Open', 'Claimed'):
            flash('This post is already closed')
            return redirect(url_for('post_detail', pid = pid))
        else:
            # Update notifications for all users interested in this post
            interest_list = query.interest_list_bypid(conn, pid)
            for row in interest_list:
                query.update_notification(conn, row['uid'], uid, pid,
                              iid=row['iid'], type='StatusChange')
            if post['post_type'] == 'Request':
                query.mark_request_fulfilled(conn, pid)
                query.close_interest(conn, pid)
            if post['post_type'] == 'Donate':
                query.mark_donate_fulfilled(conn, pid)
                query.close_interest(conn, pid)
            conn.commit()
    flash("Your request post has been marked fulfilled.")
    return redirect(url_for('profile', username=session['username']))

@app.route ('/post/<int:pid>/available/', methods = ['POST'] )
def available_post(pid):
    '''Marks a Claimed Donate post as Available and reopens outstanding offers.'''
    uid = session.get('uid')
    if not uid:
        flash('Please log in first.')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)
        if post is None:
            flash("This post doesn't exist")
            return redirect(url_for('profile', username=session['username']))
        if post['uid'] != uid:
            flash("You can't mark a post as available that is not your own")
            return redirect(url_for('profile', username=session['username']))
        else:
            if post['status'] != 'Claimed':
                flash('This post is not currently claimed')
                return redirect(url_for('post_detail', pid = pid))
            if post['post_type'] == 'Donate':
                query.mark_donate_available(conn, pid)
                query.open_interest(conn, pid)
            interest_list = query.interest_list_bypid(conn, pid)
            for row in interest_list:
                query.update_notification(conn, row['uid'], uid, pid,
                              iid=row['iid'], type='StatusChange')
            conn.commit()

    flash("Your donate post has been marked available.")
    return redirect(url_for('profile', username=session['username']))


@app.route('/post/<int:pid>/delete/', methods = ['POST'])
def delete_post(pid):
    """Deletes a Request and Donate post and closes its outstanding offers."""
    uid= session.get('uid')
    if not uid:
        flash('Please log in first.')
        return redirect (url_for('index'))

    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)

        if post is None:
            abort(404)

        if post['uid'] != uid or post['post_type'] not in ['Request', 'Donate']:
            flash("You are not authorized to delete this post.")
            return redirect(url_for('profile', username=session['username']))
        else:
            interest_list = query.interest_list_bypid(conn, pid)
            for row in interest_list:
                query.update_notification(conn, row['uid'], uid, pid,
                              iid=row['iid'], type='StatusChange')
            if post['post_type'] == 'Request':
                query.delete_request_post(conn, pid)

            elif post['post_type'] == 'Donate':
                query.delete_donate_post(conn, pid)

    flash('Your post has been deleted.')
    return redirect(url_for('profile', username = session['username']))

@app.route('/post/<int:pid>/save/', methods = ['POST'])
def save_post(pid):
    """Saves a post to the current user's saved posts."""
    uid = session.get('uid')
    if not uid:
        flash("Please log in first.")
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)
        if post is None:
            abort(404)

        query.add_saved_post(conn, uid, pid)

        flash("Post saved.")
        return redirect(url_for('post_detail', pid = pid))


@app.route('/post/<int:pid>/unsave/', methods=['POST'])
def unsave_post(pid):
    """Removes a post from the current user's saved posts."""
    uid = session.get('uid')
    if not uid:
        flash('Please log in first.')
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        query.remove_saved_post(conn, uid, pid)

    flash('Post removed from saved items.')
    return redirect(url_for('post_detail', pid=pid))


# ----- Private messaging code -------

@app.route('/chats/')
def chats():
    """Displays a list of chats for the logged-in user."""
    uid = session.get('uid')

    if not uid:
        flash('Please log in first.')
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        conversations = query.get_chats(conn, uid)

    return render_template('chats.html',
                           page_title='Chat',
                           conversations=conversations)



@app.route('/chat/<int:pid>/<int:other_uid>/', methods=['GET', 'POST'])
def chat(pid, other_uid):
    """Handles the chat functionality for a specific post and user. In this page, users can view the conversation and send messages if allowed."""
    uid = session.get('uid')

    if not uid:
        flash('Please log in first.')
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        post = query.get_post_details(conn, pid)

        if post is None:
            abort(404)

        # Check if the current user is part of the conversation
        conversations = query.get_chats(conn, uid)
        conversation = None

        for c in conversations:
            if c['pid'] == pid and c['other_uid'] == other_uid:
                conversation = c

        if conversation is None:
            flash('You are not part of this conversation.')
            return redirect(url_for('chats'))

        # Archived or canceled conversations are read-only
        can_send = (
            post['status'] not in ('Completed', 'Fulfilled')
            and (
                conversation['interest_status'] == 'Accepted'
                or (
                    post['post_type'] == 'Donate'
                    and conversation['interest_status'] == 'Pending')))

        if request.method == 'POST':
            if not can_send:
                flash('You cannot send messages in this conversation.')
            else:
                message = request.form.get('message', '').strip()

                if not message:
                    flash('Message cannot be empty.')
                else:
                    query.add_message(conn, pid, uid, other_uid, message)
                    #query.update_notification(conn, other_uid, uid, pid, 'Message')
                    flash('Message sent.')

            return redirect(url_for('chat', pid=pid, other_uid=other_uid))

        # Retrieve the conversation's messages
        messages = query.get_messages(conn, pid, uid, other_uid)

    return render_template('chat.html',
                           page_title='Chat',
                           post=post,
                           messages=messages,
                           recipient_uid=other_uid,
                           can_send=can_send,
                           recipient_username=conversation['other_username'],
                           interest_status=conversation['interest_status'])

if __name__ == '__main__':
    import sys, os
    if len(sys.argv) > 1:
        # arg, if any, is the desired port number
        port = int(sys.argv[1])
        assert(port>1024)
    else:
        port = os.getuid()
    app.debug = True
    app.run('0.0.0.0',port)
