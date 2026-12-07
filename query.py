#This file contains functions interacting with the database
import cs304dbi as dbi

dbi.conf('fahama_db')

def add_request(conn, sid, pid, status):
    '''adding interest to interest table (pid, uid, status)'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
        insert into interests (pid, uid, status)
        values (%s, %s, %s)
        on duplicate key update status='Pending'
        ''', [pid, sid, status])
        conn.commit()
        return

def accept_request(conn, iid):
    '''change the status of interest at iid to Accepted, but only if it is
    still Pending. returns true if it was accepted.'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            update interests
            set status='Accepted'
            where iid=%s and status='Pending'
        ''',[iid])
        return curs.rowcount == 1

def claim_post(conn, pid):
    '''changes a donate post from Available to Claimed. returns True if this
    call claimed it, or false if it was no longer Available'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            update posts
            set status='Claimed'
            where pid=%s and status='Available'
        ''', [pid])
        return curs.rowcount == 1

def decline_request(conn, iid):
    '''change the status of interest at iid to Declined'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            update interests
            set status='Declined'
            where iid=%s
        ''',[iid])
    conn.commit()

def interest_list_bypid(conn, pid):
    '''getting all the uid who is interested in a post with pid'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select uid, iid
            from interests
            where pid=%s
            and status in ('Pending', 'Accepted')
        ''',[pid])
        return curs.fetchall()

def get_interest_bypid(conn, pid, uid):
    '''getting post request based on pid'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select iid, pid, uid, status
            from interests
            where pid=%s and uid=%s
        ''', [pid, uid])
        return curs.fetchone()

def get_interest_byiid(conn, iid):
    '''getting post request based on iid'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select iid, pid, uid, status
            from interests
            where iid=%s
        ''', [iid])
        return curs.fetchone()

def withdraw_interest(conn, iid):
    '''change the status of iid to Withdrawn'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            update interests
            set status='Withdrawn'
            where iid=%s
        ''',[iid])
    return

def change_post_status(conn, pid, status):
    '''change the status of pid to given status'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            update posts
            set status=%s
            where pid=%s
        ''', [status, pid])
    return

def get_my_interests(conn, uid):
    '''all requests/offers the user has made, with the poster's username'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            SELECT i.iid,
                   i.status   AS interest_status,
                   p.pid, p.title, p.post_type, p.category,p.posted_at,
                   p.status   AS post_status,
                   u.username AS poster,
                   f.filename AS photo_filename
            FROM interests i
                JOIN posts p USING (pid)
                JOIN users u ON p.uid = u.uid
                LEFT JOIN picfile f ON f.pid = p.pid
            WHERE i.uid = %s
              AND p.is_deleted = 0
            ORDER BY i.status, p.posted_at DESC
        ''', [uid])
        return curs.fetchall()

def get_interest_on_my_post(conn, uid):
    """Returns pending and accepted requests or offers on the user's posts."""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            SELECT i.iid,
                   i.status   AS interest_status,
                   u.username AS requester,
                   u.uid AS requester_id,
                   p.pid, p.title, p.post_type,
                   p.category, p.posted_at,
                   p.status   AS post_status,
                   f.filename AS photo_filename
            FROM interests i
                JOIN posts p ON i.pid = p.pid
                JOIN users u ON i.uid = u.uid
                LEFT JOIN picfile f ON f.pid = p.pid
            WHERE p.uid = %s
              AND p.is_deleted = 0
              AND i.status IN ('Pending', 'Accepted')
            ORDER BY p.posted_at DESC, i.iid
        ''', [uid])
        return curs.fetchall()

#Code for donate listings & request posts
#making global variables to make life easier and to match it with the db
CATEGORIES={
    'Clothing_Shoes': 'Clothing/Shoes',
    'School_Supplies': 'School Supplies',
    'Kitchenware': 'Kitchenware',
    'Books': 'Books',
    'Technology': 'Technology',
    'Decorations_Furniture': 'Decorations/Furniture',
    'Tools_Sporting_Goods': 'Tools/Sporting Goods',
    'Miscellaneous': 'Miscellaneous',
}

#the starting statuses
INITIAL_STATUS = {'Donate':'Available','Request':'Open'}
#the statuses that are archived and hidden from Home
ARCHIVED_STATUSES = ('Completed','Fulfilled')
def add_post(conn, uid, post_type, title, description, categories):
    '''inserts a new post (donate or request) and returns the pid.
    the photo is stored separately in picfile (see add_photo)'''
    curs=dbi.cursor(conn)
    curs.execute('''
        insert into posts (uid, post_type, title, description, category,
                           status, is_deleted, posted_at)
        values (%s, %s, %s, %s, %s, %s, 0, now())
    ''', [uid, post_type, title, description, ','.join(categories),
          INITIAL_STATUS[post_type]])
    conn.commit()
    return curs.lastrowid

def add_photo(conn, pid, filename, mimetype, data):
    '''stores a post's photo in picfile table
    one photo per post; storing it in the shared DB means everyone sees it'''
    curs=dbi.cursor(conn)
    curs.execute('''
        insert into picfile (pid, filename, mimetype, photo)
        values (%s, %s, %s, %s)
        on duplicate key update filename=values(filename),
            mimetype=values(mimetype), photo=values(photo)
    ''', [pid, filename, mimetype, data])
    conn.commit()

def get_photo(conn, filename):
    '''returns {mimetype, photo} for a photo filename, or None'''
    curs=dbi.dict_cursor(conn)
    curs.execute('''
        select mimetype, photo from picfile where filename = %s
    ''', [filename])
    return curs.fetchone()

#statuses a post can have while it still shows on Home (used by the filter)
ACTIVE_STATUSES = ('Available', 'Claimed', 'Open')


def get_all_active_posts(conn, keyword='', post_type='', categories=[],
                         statuses=[], sort='newest'):
    '''returns the posts shown on home after search, filter and sort.
    keyword matches the title or description; a post matches the category
    filter if it has at least one chosen category; no categories/statuses
    chosen means no filtering on them. everything is done in one query.'''
    #only allow real values, so the placeholders below stay sensible
    categories= [c for c in categories if c in CATEGORIES]
    statuses= [st for st in statuses if st in ACTIVE_STATUSES]

    where= ["p.is_deleted = 0",
             "p.status not in ('Completed', 'Fulfilled')"]
    params= []
    if keyword:
        where.append("(p.title like %s or p.description like %s)")
        params += ['%' + keyword + '%'] * 2
    if post_type:
        where.append("p.post_type = %s")
        params.append(post_type)
    if categories:
        #using sql's FIND_IN_SET as it checks one category in it
        where.append('(' + ' or '.join(['find_in_set(%s, p.category)']
                                       * len(categories)) + ')')
        params += categories
    if statuses:
        where.append('p.status in (' + ', '.join(['%s'] * len(statuses)) + ')')
        params+= statuses
    order= 'ASC' if sort== 'oldest' else 'DESC'
    curs= dbi.dict_cursor(conn)
    curs.execute('''
        select p.pid, p.uid, u.username, p.post_type, p.title,
               p.description, p.category, f.filename as photo_filename,
               p.status, p.posted_at
        from posts p join users u using (uid)
                     left join picfile f using (pid)
        where ''' + ' and '.join(where) + '''
        order by p.posted_at ''' + order, params)
    return curs.fetchall()

def get_post_details(conn, pid):
    '''returns a non-deleted post with its author's username'''
    curs = dbi.dict_cursor(conn)
    curs.execute('''
        select p.pid, p.uid, u.username, p.post_type, p.title,
               p.description, p.category, f.filename as photo_filename,
               p.status, p.is_deleted, p.posted_at
        from posts p join users u using (uid)
                     left join picfile f using (pid)
        where p.pid = %s and p.is_deleted = 0
    ''', [pid])
    return curs.fetchone()

def update_post(conn, pid, title, description, categories):
    '''updates a post with a new title, description and categories'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
            update posts
            set title=%s, description=%s, category=%s
            where pid = %s and is_deleted = 0''',
            [title, description, ','.join(categories), pid])
    conn.commit()

def mark_request_fulfilled(conn, pid):
    """Marks a request post as Fulfilled"""
    with dbi.cursor(conn) as curs:
        curs.execute('''
        update posts
        set status = 'Fulfilled'
        where pid = %s and post_type = 'Request'
        and is_deleted = 0''',
        [pid])
    #commit with close_interest

def mark_donate_fulfilled(conn, pid):
    """Marks a donate post as Fulfilled"""
    with dbi.cursor(conn) as curs:
        curs.execute('''
        update posts
        set status = 'Completed'
        where pid = %s and post_type = 'Donate'
        and is_deleted = 0''',
        [pid])
    #commit with close_interest

def close_interest(conn, pid):
    """closes its outstanding offers."""
    with dbi.cursor(conn) as curs:
        curs.execute('''
        update interests
        set status = 'Closed'
        where pid = %s and status in
        ('Pending', 'Accepted')''', [pid])
    #commit with mark_post_fulfilled

def delete_request_post(conn, pid):
    '''Soft deletes a Request post and closess its offers'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
        update posts
        set is_deleted = 1
        where pid=%s and post_type = 'Request'
        and is_deleted = 0''',
        [pid])

        curs.execute('''
        update interests
        set status = 'Closed'
        where pid = %s and status in ('Pending', 'Accepted')
        ''', [pid])
    conn.commit()

def delete_donate_post(conn, pid):
    '''Soft deletes a Donate post and closes its offers'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
        update posts
        set is_deleted = 1
        where pid=%s and post_type = 'Donate'
        and is_deleted = 0''',
        [pid])

        curs.execute('''
        update interests
        set status = 'Closed'
        where pid = %s and status in ('Pending', 'Accepted')
        ''', [pid])
    conn.commit()

def is_saved_post(conn, uid, pid):
    '''checks whether a user has saved a post'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select sid from saved_posts
        where uid = %s and pid=%s''', [uid, pid])
        return curs.fetchone() is not None

def add_saved_post(conn, uid, pid):
    '''saves a post for the user. saved_posts has unique constraint so
    insert ignore skips posts already saved without a separate check'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
            insert ignore into saved_posts (uid, pid)
            values (%s, %s)
        ''', [uid, pid])
    conn.commit()

def remove_saved_post(conn, uid, pid):
    '''removes a post from the user's saved posts'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
        delete from saved_posts
        where uid=%s and pid=%s''',
        [uid, pid])
    conn.commit()

def add_message(conn, pid, sender_uid, recipient_uid, message):
    '''adds a message to the messages table'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
            insert into messages (pid, sender_uid, recipient_uid, message, sent_at)
            values (%s, %s, %s, %s, now())
        ''', [pid, sender_uid, recipient_uid, message])
    conn.commit()

def get_messages(conn, pid, user1_uid, user2_uid):
    '''retrieves messages for a specific post between two users'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select mid, pid, sender_uid, recipient_uid, message, sent_at
            from messages
            where pid = %s and
                  ((sender_uid = %s and recipient_uid = %s) or
                   (sender_uid = %s and recipient_uid = %s))
            order by sent_at asc
        ''', [pid, user1_uid, user2_uid, user2_uid, user1_uid])
        return curs.fetchall()


def get_chats(conn, uid):
    '''Retrieves the user's private conversations.'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            SELECT p.pid, p.title, p.post_type,
                   p.status AS post_status,
                   i.status AS interest_status,
                   u.uid AS other_uid,
                   u.username AS other_username
            FROM interests i
            JOIN posts p ON i.pid = p.pid
            JOIN users u ON (i.uid = u.uid OR p.uid = u.uid)
                AND u.uid != %s
            WHERE (i.uid = %s OR p.uid = %s)
                AND p.is_deleted = 0
                AND (
                    i.status = 'Accepted'
                    OR (
                        i.status = 'Pending'
                        AND p.post_type = 'Donate'
                        AND p.uid = %s
                    )
                    OR EXISTS (
                        SELECT 1 FROM messages m
                        WHERE m.pid = p.pid
                        AND (
                            (m.sender_uid = p.uid
                             AND m.recipient_uid = i.uid)
                            OR
                            (m.sender_uid = i.uid
                             AND m.recipient_uid = p.uid)
                        )
                    )
                )
            ORDER BY p.posted_at DESC
        ''', [uid, uid, uid, uid])
        return curs.fetchall()

def change_status(conn, iid, new_status):
        ''' Example: user changes the status of their post from 'Claimed' to 'Available'
        if arrangements fell through. This function updates the status of the interest with the given iid to the new_status.'''
        with dbi.cursor(conn) as curs:
            curs.execute('''
                update interests
                set status = %s
                where iid = %s
            ''', [new_status, iid])
            conn.commit()

def fetch_user_posts(conn, uid):
    '''Fetches the user's active, archived, and saved posts from the database.'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''SELECT p.pid, p.uid, p.post_type, p.title,
        p.description, p.category, p.status, p.posted_at,
        u.username, f.filename AS photo_filename
        FROM posts p
        JOIN users u ON p.uid = u.uid
        LEFT JOIN picfile f ON p.pid = f.pid
        WHERE p.uid = %s
        AND p.is_deleted = 0
        AND p.status NOT IN ('Completed', 'Fulfilled')
        ORDER BY p.posted_at DESC''', [uid])
        active_posts = curs.fetchall()

        curs.execute('''SELECT * from posts where uid = %s and is_deleted = 0
        and status in ('Completed', 'Fulfilled')
        order by posted_at desc''', [uid])
        archived_posts = curs.fetchall()

        curs.execute('''SELECT posts.* from posts join saved_posts
        on posts.pid = saved_posts.pid where saved_posts.uid = %s
        and posts.is_deleted = 0 order by saved_posts.sid desc''', [uid])
        saved_posts = curs.fetchall()

    return active_posts, archived_posts, saved_posts

    def fetch_user_interests(conn, uid):
        '''Fetches the user's interests from the database.'''
        with dbi.dict_cursor(conn) as curs:
            curs.execute('''SELECT i.iid, i.pid, i.uid, i.status,
            p.title, p.post_type, p.status AS post_status,
            u.username AS poster_username
            FROM interests i
            JOIN posts p ON i.pid = p.pid
            JOIN users u ON p.uid = u.uid
            WHERE i.uid = %s
            AND p.is_deleted = 0
            ORDER BY i.iid DESC''', [uid])
            interests = curs.fetchall()
        return interests

def mark_donate_available(conn, pid):
    """Marks a donate post as Available"""
    with dbi.cursor(conn) as curs:
        curs.execute('''
        update posts
        set status = 'Available'
        where pid = %s and post_type = 'Donate'
        and is_deleted = 0''',
        [pid])
    #commit with re-open interest

def open_interest(conn, pid):
    """re-opens a post's outstanding offers."""
    with dbi.cursor(conn) as curs:
        curs.execute('''
        update interests
        set status = 'Pending'
        where pid = %s and status in
        ('Closed')''', [pid])

# -----Comments----

def add_comment(conn, pid, uid, comment, parent_cid=None):
    '''adds a comment to a post and returns its cid.
    parent_cid is None for a top-level comment,or the cid of the
    comment being replied to'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
            insert into comments (pid, uid, parent_cid, comment, posted_at)
            values (%s, %s, %s, %s, now())
        ''', [pid, uid, parent_cid, comment])
        conn.commit()
        return curs.lastrowid

def get_comment(conn, cid):
    '''returns one comment or None'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select cid, pid, uid, parent_cid
            from comments
            where cid = %s
        ''', [cid])
        return curs.fetchone()

def get_comments(conn, pid):
    '''returns the top level comments on a post newest first.
    each comment has a replies list with its replies oldest first'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select c.cid, c.parent_cid, c.comment, c.posted_at, u.username
            from comments c join users u using (uid)
            where c.pid = %s
            order by c.posted_at desc, c.cid desc
        ''', [pid])
        rows = curs.fetchall()

    #finds the top level comments first
    top_level= []
    for row in rows:
        if row['parent_cid'] is None:
            row['replies'] = []
            top_level.append(row)

    #puts each reply under its comment
    #rows are newest first so inserts at the front to get oldest first
    by_cid={}
    for comment in top_level:
        by_cid[comment['cid']]= comment
    for row in rows:
        if row['parent_cid'] in by_cid:
            by_cid[row['parent_cid']]['replies'].insert(0, row)
    return top_level

def update_notification(conn, recipient_uid, actor_uid, pid, type, iid=None, cid=None,):
    """insert new notification when an action is made"""
    with dbi.cursor(conn) as curs:
        curs.execute('''
            insert into notifications
            (recipient_uid, actor_uid, pid, iid, cid, type, is_read, created_at)
            values (%s, %s, %s, %s, %s, %s, 0, now())
        ''', [recipient_uid, actor_uid, pid, iid, cid, type])
        conn.commit()

def get_notification(conn, uid):
    """get all notifications for uid, newest first"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select n.nid, n.pid, n.iid, n.cid, n.type, n.is_read, n.created_at,
                u.username as actor,
                p.title, p.post_type, p.status as post_status, p.is_deleted,
                c.comment
            from notifications n
                join users u on n.actor_uid = u.uid
                join posts p on n.pid = p.pid
                left join comments c on n.cid = c.cid
            where n.recipient_uid = %s
            order by n.created_at desc
        ''', [uid])
        return curs.fetchall()

def change_read_status(conn, nid, status):
    '''mark notification nid as read'''
    with dbi.cursor(conn) as curs:
        curs.execute('''
            update notifications
            set is_read = %s
            where nid=%s
        ''', [status, nid])
        conn.commit()

def get_notification_status_bynid(conn, nid):
    '''get notification that has nid'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select is_read
            from notifications
            where nid=%s
        ''', [nid])
    return curs.fetchone()


def get_active_posts(conn, uid):
    '''Retrieves the active posts of a user'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select p.pid, p.uid, p.post_type, p.title,
                   p.description, p.category, p.status,
                   p.posted_at, u.username,
                   f.filename as photo_filename
            from posts p
            join users u on p.uid = u.uid
            left join picfile f on p.pid = f.pid
            where p.uid = %s and p.is_deleted = 0
            and p.status not in ('Completed', 'Fulfilled')
            order by p.posted_at desc
        ''', [uid])
        return curs.fetchall()

def get_archived_posts(conn, uid):
    '''REtrieves the user's archived posts.'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select p.*, u.username, f.filename as photo_filename
            from posts p
            join users u on p.uid = u.uid
            left join picfile f on p.pid = f.pid
            where p.uid = %s and p.is_deleted = 0 and p.status in ('Completed', 'Fulfilled')
            order by p.posted_at desc
        ''', [uid])
        return curs.fetchall()

def get_saved_posts(conn, uid):
    '''Retrieves the user's saved posts.'''
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''
            select p.*, u.username, f.filename as photo_filename
            from posts p
            join saved_posts s on p.pid = s.pid
            join users u on p.uid = u.uid
            left join picfile f on p.pid = f.pid
            where s.uid = %s and p.is_deleted = 0
            order by p.posted_at desc''', [uid])
        return curs.fetchall()