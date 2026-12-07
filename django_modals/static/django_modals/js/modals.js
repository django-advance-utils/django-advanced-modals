/*
    Displays stacked modals with increasing z-index and backdrop
    Processes response from View which can be either

        1. html to redisplay
        2. json commands to process
        3. file attachment to download

    modals contained in <div> with id modal-%no% which is created initially and destroyed on hidden
*/
if (typeof django_modal == 'undefined') {
    var django_modal = function () {
        var window_width = 1022;
        // How long show_modal waits for a modal before giving up on it. It guards against a request that never
        // comes back; it is not a budget. At 4 seconds a modal that was merely slow to draw was abandoned while the
        // server was still drawing it. An asynchronous post that takes the default waits as long. A page can still
        // set django_modal.timeout.
        var timeout = 30000;
        var open_modals = 0;
        var modals = []
        var process_lock = false;
        var post_load_event = new CustomEvent('modalPostLoad');
        var target;
        // Modals whose hide has started and whose hidden.bs.modal has not arrived yet. A close is
        // only half done when the command returns: Bootstrap runs the fade, and the modal is taken
        // off the stack in hidden.bs.modal. Everything a response sends after its close is meant
        // for the modal underneath, so it has to wait for that -- see hold_commands_while_closing.
        // A counter, not a flag: one response may close two modals (see close below).
        var closing_modals = 0;
        // How long a close may go without its modal leaving the page before the watchdog looks at
        // it. Longer than the rest of an entrance and the fade put together, so it never steps in
        // on a close that is going as it should.
        var close_hold_timeout = 2000;

        // ajax_helpers pauses a response's remaining commands while ajax_busy is set, and close set
        // it to stand for "a modal is going". It cannot: it is one flag shared by every request on
        // the page, and ajax_error and each response's own handler clear it, so any request that
        // landed during the fade let the rest of the commands run with the closing modal still on
        // top. send_inputs posts to the top modal, so a set_value meant for the modal underneath
        // fired that modal's triggers against the closing one, and a modal with no handler for the
        // ajax name takes the post as a submit of its own form: an add modal saved itself over and
        // over, each save sending the same commands back, and the loop ended by saving the form
        // beneath it too. Reading closing_modals through the same flag keeps a close held until
        // hidden.bs.modal regardless of what else finishes meanwhile.
        function hold_commands_while_closing() {
            var busy = ajax_helpers.ajax_busy;
            Object.defineProperty(ajax_helpers, 'ajax_busy', {
                get: function () { return busy || closing_modals > 0 },
                set: function (value) { busy = value },
                configurable: true,
            });
        }
        hold_commands_while_closing();

        // A close holds the queue once and releases it once; closing_modals is a count of the holds
        // still standing. Each hold knows the modal it is for, so a modal's hidden.bs.modal lets go
        // of that modal's holds and nobody else's.
        var closing_holds = [];

        function hold_for_close(modal_element) {
            var hold = {modal: modal_element[0], released: false};
            closing_holds.push(hold);
            closing_modals += 1;
            watch_close_hold(hold);
            return hold;
        }

        // The watchdog used to let a hold go when its time was up whether or not the modal had
        // gone, and when it had not, everything after the close -- written for the modal
        // underneath -- ran against the one still on top. send_inputs posts to the top modal, and
        // a modal with no handler for the button takes the post as a submit of its own form, so a
        // form that had already saved saved again, and the close each save answered with took
        // down the modal beneath it as well. Releasing it is no answer, and neither is throwing
        // the commands away: they belong to ajax_helpers' queue, and dropping them would leave a
        // saved form open with the form beneath it never told, for someone to save again by hand.
        // So a hold is let go only once its modal has left the page. While the modal is still
        // there the watchdog asks for the hide again and looks again a period later; a modal taken
        // out of the DOM by other means is released at the next look.
        function watch_close_hold(hold) {
            window.setTimeout(function () {
                if (hold.released) {
                    return;
                }
                if (hold.modal !== undefined && document.body.contains(hold.modal)) {
                    hide_modal($(hold.modal), hold);
                    if (!hold.released) {
                        watch_close_hold(hold);
                    }
                } else {
                    release_close_hold(hold);
                }
            }, close_hold_timeout);
        }

        function release_close_hold(hold) {
            var index = closing_holds.indexOf(hold);
            if (index > -1) {
                closing_holds.splice(index, 1);
            }
            if (hold.released) {
                return;
            }
            hold.released = true;
            closing_modals -= 1;
        }

        function release_close_holds(modal) {
            closing_holds.filter(function (hold) {
                return hold.modal === modal;
            }).forEach(release_close_hold);
        }

        // Bootstrap 4 keeps a modal's instance in jQuery data, Bootstrap 5 in a registry of its own.
        // Bootstrap 4's bundle sets a bootstrap global too, but its Modal has no getInstance.
        function bootstrap_modal(modal_element) {
            var instance = modal_element.data('bs.modal');
            if (!instance && typeof bootstrap !== 'undefined' && bootstrap.Modal !== undefined
                    && typeof bootstrap.Modal.getInstance === 'function') {
                instance = bootstrap.Modal.getInstance(modal_element[0]);
            }
            return instance;
        }

        // Bootstrap's hide does nothing at all while a modal is still running its entrance (about
        // 300ms of fade and slide): no hide.bs.modal, no hidden.bs.modal. A form submitted as it
        // appears is answered inside that, and its close was simply lost; the modal stayed, and
        // the hold waited out the watchdog. A modal that is still opening is hidden once it has
        // opened instead. _isTransitioning and _isShown are the two fields Bootstrap's own hide
        // checks before it gives up; both versions name them the same.
        //
        // A page may also refuse the hide on purpose, by preventing hide.bs.modal. That modal is
        // staying because the page says so, and what comes next is the page's business: holding
        // would leave the page waiting on itself whenever it settles the refusal with a request
        // of its own. The hold is let go at once, as the page's own ajax_busy = false did before
        // the hold existed. Bootstrap's hide clears _isShown only once nothing has refused it, so
        // a modal still shown, and not moving, when the hide returns was refused -- by whichever
        // handler, even one that also stopped the event before any listener of ours could see it.
        function hide_modal(modal_element, hold) {
            // An entrance that outlasts the watchdog leaves a shown.bs.modal callback queued from
            // each look. Once one hide has been refused the hold is gone, and the rest must not
            // try again: that would close a modal the page chose to keep.
            if (hold.released) {
                return;
            }
            var instance = bootstrap_modal(modal_element);
            if (instance && instance._isTransitioning && instance._isShown) {
                modal_element.one('shown.bs.modal', function () {
                    hide_modal(modal_element, hold);
                });
                return;
            }
            modal_element.modal('hide');
            instance = bootstrap_modal(modal_element);
            if (instance && instance._isShown && !instance._isTransitioning) {
                release_close_hold(hold);
            }
        }

        ajax_helpers.command_functions.reload = function () {
            if (open_modals > 1) {
                ajax_helpers.command_functions.close()
            } else {
                if (determine_type() !== 'popup') {
                    ajax_helpers.ajax_busy = true
                    location.reload();
                } else {
                    window.opener.postMessage({commands: [{function: 'reload'},], initurl: target}, target);
                    window.close();
                }
            }
        }

        ajax_helpers.command_functions.close = function (command) {
            // A response may send more closes than there are modals open: a view that deletes an
            // object closes both the confirm and the form behind it, and the same view can be
            // reached with only the confirm on screen. Without this guard the extra close threw on
            // an empty stack, and every command after it in the response was dropped.
            if (modals.length === 0) {
                return
            }
            if (command !== undefined && command.no_refresh === true){
                modals[modals.length-1].no_refresh = true
            }
            if (determine_type() === 'popup') {
                window.close()
            } else {
                // The hold is what marks the page busy now. Setting ajax_busy as well would set the
                // flag behind the accessor, which only hidden.bs.modal clears, so a close whose
                // hidden never came would stay busy however long after the watchdog had let the
                // hold go -- the stuck queue the watchdog is there to prevent.
                var modal_element = modal_div();
                hide_modal(modal_element, hold_for_close(modal_element));
            }
        }
        ajax_helpers.command_functions.overwrite_modal = function (command) {
            if (command.selector === undefined){
                command.selector = '#' + django_modal.active_modal_container_id()
            }
            ajax_helpers.command_functions.html(command)
            init_modal_container($(command.selector))
        }
        ajax_helpers.command_functions.show_modal = function (command) {
            show_modal(command.modal);
        }
        ajax_helpers.command_functions.modal_html = function (command) {
            ajax_helpers.ajax_busy = true
            create_modal(command.html);
        }
        ajax_helpers.command_functions.post_modal = function (command) {
            send_inputs(command.button,command.options);
        }

        ajax_helpers.command_functions.modal_refresh_trigger = function (command) {
            disable_enter_key();
            $(command.selector).trigger('modalPostLoad', [django_modal.active_modal_container_id()])
        }

        if (window.opener != null) {
            target = window.opener.location.href
        }

        function determine_type() {
            if (typeof (form_url) == 'undefined') {
                    return 'modal'
            } else {
                switch (open_modals) {
                    case 1:
                        return 'popup'
                    default:
                        return 'modal'
                }
            }
        }

        function create_modal(modal_html) {
            var modal_container
            release_post_holds();
            open_modals += 1;
            modals.push({id: active_modal_container_id()})
            if (modal_html !== "") {
                modal_container = $('<div>', {id: active_modal_container_id()}).appendTo('body');
                modal_container.html(modal_html);
            } else{
                modal_container = $('#' + active_modal_container_id())
            }
            if (open_modals === 1) {
                var backdrop = $('<div>', {class: 'modal-backdrop fade'}).appendTo('body');
                window.setTimeout(function () {
                    $(backdrop).addClass('show')
                }, 50)
            }
            set_backdrop_z();
            init_modal_container(modal_container)
            /*
            window.onbeforeunload = function() {
                if (open_modals > 0){
                       return "Do you really want to leave our brilliant application?";
                }
            };
            */
        }

        function disable_enter_key(){
            $('input:not(.select2-search__field)', modal_div()).keydown(function (e) {
                if (e.keyCode === 13) {
                    e.preventDefault();
                    var form_no_enter = $('form', modal_div()).attr('no-enter')
                    var flag_no_enter = (form_no_enter !== undefined) && (form_no_enter !== false)
                    if ($(this).hasClass('no-enter') || flag_no_enter){
                        var el = $('input, button, select', modal_div())
                        el[el.index(this) + 1].focus()
                    } else {
                        $('.modal-submit')[0].click()
                    }
                    return false;
                }
            });
        }

        function init_modal_container(modal_container){
            var left_pos;
            var modal_element = modal_container.children();
            modal_element.css('z-index', 1040 + (10 * open_modals));
            modal_element.modal({'backdrop': false})
            var modal_dialog = $('.modal-dialog', modal_element).first()
            if ((document.documentElement.clientWidth - modal_dialog.width()) > 20){
                left_pos = open_modals*10 - 20
            } else {
                left_pos = 5
                modal_dialog.width(document.documentElement.clientWidth-20)
            }
            modal_dialog.css({top: open_modals*10 - 10, left: left_pos});
            modal_element.on('hidden.bs.modal', function (event) {
                release_close_holds(this);
                $(this).parent().remove();
                open_modals -= 1;
                if (open_modals === 0){
                    $('.modal-backdrop').remove()
                }
                window.djangoModalCount = open_modals;
                var closing_modal = modals.pop()
                set_backdrop_z();
                open_modals && $(document.body).addClass('modal-open');
                ajax_helpers.set_ajax_busy(false, true);
                if (open_modals > 0 && closing_modal.no_refresh !== true) {
                    send_inputs('refresh_modal')
                }
            });
            modal_element.on('shown.bs.modal', function (event) {
                if(open_modals > 1) {
                    $(document).off('focusin.modal');
                }
                var modalDiv = modal_div()
                var data_focus = modalDiv.attr('data-focus');
                if(typeof (data_focus) == 'undefined' || data_focus === 'true') {
                    $(this).find('input[type!="hidden"],select').first().focus();
                }
                ajax_helpers.set_ajax_busy(false, true);
                window.djangoModalCount = open_modals;
            });
            disable_enter_key()

            // modalPostLoad used toconfigure datepicker/select2 etc
            if (determine_type() === 'popup') {
                window.resizeTo(window_width, $(document).height() + window.outerHeight - window.innerHeight)
            }
            modal_container.trigger('modalPostLoad', [active_modal_container_id()])
            //modal_container.draggable({handle: ".modal-header"});
            if (open_modals > 1 || window.opener == null) {
                $('.modal-dialog').draggable({handle: ".modal-header"});
            }
        }

        function additional_parameters(params) {
            if (typeof (params) == 'undefined') params = {};
            params.modal_id = active_modal_container_id();
            params.modal_page_url = window.location.pathname;
            if (window.location.search !== undefined && window.location.search !==null && window.location.search !==''){
                params.modal_querystring = window.location.search;
            }
            return params;
        }

        function process_commands_lock(commands) {
            if (!process_lock && !ajax_helpers.ajax_busy) {
                process_lock = true;
                ajax_helpers.process_commands(commands);
                process_lock = false
            }
        }

        function active_modal_container_id(index) {
            if (typeof (index) == 'undefined') index = 0;
            return 'modal-' + (open_modals + index).toString()
        }

        function get_modal_container(index) {
            return $('#' + active_modal_container_id(index))
        }

        function modal_div(index) {
            return get_modal_container(index).children()
        }

        function set_backdrop_z() {
            $('.modal-backdrop').css('z-index', 1039 + (10 * open_modals));
        }

        function show_modal(modal_url, slug, params) {
            var ajax_url;
            if (ajax_helpers.ajax_busy){
                return;
            }
            ajax_helpers.set_ajax_busy(true, true);
            if (typeof slug != 'undefined') {
                ajax_url = modal_url + slug + '/?'
            } else {
                ajax_url = modal_url + '?'
            }

            $.ajax({
                url: ajax_url + $.param(additional_parameters(params)),
                timeout: django_modal.timeout,
            }).done(function (response) {
                create_modal(response);
            }).fail(function (jqXHR, textStatus) {
                show_modal_failed(ajax_url, jqXHR, textStatus);
            })
        }

        // Set as the page starts to unload: a request still in flight then fails with no status, and that is the
        // user leaving, not something to tell them about. A page that asks before it is left may be stayed on, so
        // the flag lapses if the page is still here a second later.
        var unloading = false;
        window.addEventListener('beforeunload', function () {
            unloading = true;
            window.setTimeout(function () {
                unloading = false;
            }, 1000);
        });

        // show_modal's request failed: an error status, no answer within django_modal.timeout, or no connection.
        // show_modal marked the page busy for the request, and since ajax_helpers stopped listening to jQuery's
        // ajaxError nothing else clears that, so every later show_modal on the page returned at its busy check
        // with no request and no message. The page is freed first, then the user is told: without it the click
        // looks as if it never registered. An error status is named in the console line only: the number means
        // nothing to the user.
        function show_modal_failed(url, jqXHR, textStatus) {
            ajax_helpers.set_ajax_busy(false, true);
            if (unloading || textStatus === 'abort') {
                return;
            }
            console.error('django_modal: ' + url + ' failed to open: ' +
                (jqXHR.status ? 'error ' + jqXHR.status : textStatus));
            var message;
            if (textStatus === 'timeout') {
                message = 'This took too long to open. Please try again.';
            } else if (jqXHR.status) {
                message = 'Something went wrong opening this. Please try again.';
            } else {
                message = 'The server could not be reached. Check your connection and try again.';
            }
            create_modal(error_modal_html(message));
            // Closing it must not refresh a modal underneath: nothing was chosen in it.
            modals[modals.length - 1].no_refresh = true;
        }

        // The markup AjaxMessagesMixin.error_message draws (django_modals/message.html), built here because the
        // server is what did not answer. `message` is one of show_modal_failed's own sentences, never a response.
        function error_modal_html(message) {
            return '<div class="modal show fade" tabindex="-1" role="dialog" aria-hidden="true" ' +
                'data-backdrop="static" data-keyboard="false">' +
                '<div class="modal-dialog modal-md" role="document"><div class="modal-content">' +
                '<div class="modal-header"><div class="modal-title">Error</div></div>' +
                '<div class="modal-body"><div class="d-flex">' +
                '<div class="align-self-center px-4 text-danger"><i class="fas fa-exclamation-circle fa-2x"></i></div>' +
                '<div class="d-inline-block">' + message + '</div></div>' +
                '<div class="form-buttons text-center"><div class="btn-group">' +
                '<button onclick=\'django_modal.process_commands_lock([{"function": "close"}])\' ' +
                'class="btn btn-success" type="button">OK</button>' +
                '</div></div></div></div></div></div>';
        }

        // 'body' and 'commands' come after the server has answered, and 'timeout' and 'network' may:
        // in each the form may well have been saved, so they never suggest sending it again. An error
        // status is not named (the console line has it), apart from 413, which the user can act on.
        function post_failed_message(response, reason) {
            if (reason === 'commands' || reason === 'body') {
                return 'The form was sent, but its answer could not be shown. Refresh the page to see where it stands.';
            }
            if (reason === 'status' && response && response.status === 413) {
                return 'The file is too large to upload.';
            }
            if (reason === 'status' && response) {
                return 'The server could not take the form. Please try again.';
            }
            if (reason === 'timeout') {
                return 'No answer came in time, so the form may or may not have been saved. ' +
                    'Refresh the page to see where it stands.';
            }
            return 'The connection was lost, so the form may or may not have been saved. ' +
                'Refresh the page to see where it stands.';
        }

        function set_held(controls, held) {
            controls.prop('disabled', held);
            // A toggle refuses clicks while its checkbox is disabled, but only greys out once told.
            controls.filter(function () {
                return $(this).data('bs.toggle') !== undefined;
            }).bootstrapToggle('update', true);
        }

        function set_editors_held(modal_element, held) {
            // Disabling a TinyMCE editor's textarea leaves the editor itself editable.
            if (typeof (tinymce) == 'undefined') return [];
            var editors = (tinymce.get && tinymce.get()) || tinymce.editors || [];
            var changed = [];
            for (var i = 0; i < editors.length; i++) {
                var editor = editors[i];
                if (!modal_element.contains(editor.getElement())) continue;
                if (editor.mode && editor.mode.set) {
                    if (held && editor.mode.get() === 'readonly') continue;
                    editor.mode.set(held ? 'readonly' : 'design');
                } else {
                    if (held && editor.readonly) continue;
                    editor.setMode(held ? 'readonly' : 'design');
                }
                changed.push(editor);
            }
            return changed;
        }

        // Holds still standing. A hold's job is over once its post is answered, whatever the answer:
        // the error path releases its own, and a modal going on top (a message, a confirm, any
        // modal_html) releases them all in create_modal. Left held under that modal, the form would
        // be refreshed when it closed with every field disabled, so posted empty and redrawn blank.
        var post_holds = [];

        function release_post_holds() {
            while (post_holds.length > 0) {
                post_holds.pop().release();
            }
        }

        // A form with a progress bar is posted while it is held, so the page goes on drawing the
        // bar and a second click cannot submit the form again (which is what posting synchronously
        // was for). Every field is held, not only the buttons: the post carries what was on screen
        // at the click, and a change made during the upload would be dropped without a word. If the
        // post fails the form is given back with the reason under the bar; otherwise the response
        // redraws the modal, closes it, leaves the page or puts a modal on top (see post_holds).
        function hold_modal_while_posting(modalDiv, options) {
            // Only the top modal can post, so any hold still standing has had its answer: one
            // whose modal was redrawn or closed holds nothing on the page.
            release_post_holds();
            var controls = modalDiv.find(':input:not(:disabled)');
            // The modal's own bar: every progress bar has the same id, and one may be on the page
            // or on a modal underneath.
            var bar = modalDiv.find(options.progress.selector);
            modalDiv.find('.modal-post-failed').remove();
            set_held(controls, true);
            var editors = set_editors_held(modalDiv[0], true);
            bar.addClass('progress-bar-striped progress-bar-animated');
            var hold = {
                released: false,
                release: function () {
                    if (hold.released) return;
                    hold.released = true;
                    set_held(controls, false);
                    for (var i = 0; i < editors.length; i++) {
                        if (editors[i].mode && editors[i].mode.set) {
                            editors[i].mode.set('design');
                        } else {
                            editors[i].setMode('design');
                        }
                    }
                    bar.removeClass('progress-bar-striped progress-bar-animated');
                }
            };
            post_holds.push(hold);
            var on_error = options.error;
            var url = modalDiv.attr('data-url');
            return $.extend({}, options, {
                error: function (response, reason) {
                    // ajax_helpers logs nothing for a post that passes its own error, so the line with the
                    // status is written here.
                    console.error('django_modal: the form post to ' + url + ' failed: ' +
                        (reason === 'status' && response ? 'error ' + response.status : reason));
                    hold.release();
                    bar.css('width', '0%').text('');
                    var message = $('<div class="modal-post-failed text-danger mt-1"></div>')
                        .text(post_failed_message(response, reason));
                    // A form may ask for a progress bar without drawing one; the reason still shows.
                    var progress = bar.closest('.progress');
                    if (progress.length > 0) {
                        message.insertAfter(progress);
                    } else {
                        message.appendTo(modalDiv.find('.modal-body').first());
                    }
                    if (on_error) on_error(response, reason);
                }
            });
        }

        function send_inputs(button_name, options) {
            options = (options === undefined) ? {} :  options;
            // Posted synchronously so a second click cannot submit the form again. That freezes the
            // page until the response, and a synchronous request reports no upload progress, so a
            // form with a progress bar is posted asynchronously and held instead (single form only:
            // a modal of several forms is posted as JSON, and as before).
            options['sync'] = true;
            var timeout = django_modal.timeout;
            if (typeof (options["post_timeout"]) != 'undefined') {
                timeout = options["post_timeout"];
            }
            var params
            var property
            if (typeof (button_name) == 'object') {
                params = button_name
            } else if (typeof (button_name) != 'undefined') {
                params = {'button': button_name}
            } else {
                params = {}
            }
            params = additional_parameters(params);
            var modalDiv = modal_div()
            var modal_url = modalDiv.attr('data-url')
            var modal_type = modalDiv.attr('data-modaltype')
            if (modal_type !== undefined){
                params['modal_type'] = modal_type
            }
            if (typeof (tinymce) != 'undefined') tinymce.triggerSave();

            var forms = modalDiv.find('form')
            if (forms.length > 1) {
                var data = {}
                for (var f of forms) {
                    var form_data = new FormData(f)
                    data[f.id] = {}
                    for (var d of form_data.entries()) {
                        if (Array.isArray(data[f.id][d[0]])) {
                            data[f.id][d[0]].push(d[1])
                        } else if (data[f.id][d[0]] != undefined)
                        {
                            data[f.id][d[0]] = [data[f.id][d[0]], d[1]]
                        } else{
                            data[f.id][d[0]] = d[1]
                        }
                    }
                }
                for (property in params) {
                    data[property] = params[property]
                }
                // The caller's error and quiet go with the post, as post_data takes them below: without
                // them a failed post here showed the default notice even to a caller that asked for none.
                var ajax_data = {'data': data, url: modal_url, error: options.error, quiet: options.quiet}
                ajax_helpers.post_json(ajax_data, timeout)
            } else {
                data = new FormData(forms[0])
                for (property in params) {
                    data.append(property, params[property])
                }
                if (options.progress !== undefined) {
                    options['sync'] = false;
                    if (typeof (options["post_timeout"]) == 'undefined') {
                        // The default timeout, which a large upload can outlast. A
                        // synchronous request was never timed out, so neither is this one.
                        timeout = 0;
                    }
                    // After the FormData is built, so it carries what was on screen at the click.
                    options = hold_modal_while_posting(modalDiv, options);
                }
                ajax_helpers.post_data(modal_url, data, timeout, options)
            }
        }

        function url_change(url, key, value) {
            var split_url = url.split('/')
            var slug = split_url[split_url.length - 2]
            var split_slug = slug.split('-')
            if (split_slug.length === 1) {
                split_slug = ['pk', slug]
            }
            split_slug.push(key)
            split_slug.push(value)
            split_url[split_url.length - 2] = split_slug.join('-')
            return split_url.join('/')
        }

        function process_event(event) {
            if (open_modals === 0 && window.location.href === event.data.initurl) {
                process_commands(event.data.commands)
            }
        }
        window.addEventListener("message", process_event)
        function load_external_modal(document, html) {
            if (typeof document.modal == 'undefined') {
                window.setTimeout(function () {
                    load_external_modal(document, html)
                }, 100)
            } else {
                doc.django_modal.create_modal(html)
            }
        }

        function minimise(button) {

            var modal_container = get_modal_container();
            var modal_name = modal_div().attr('data-url')
            modal_name = url_change(modal_name, 'modalstyle', 'window')
            var doc = window.open(modal_name, "", "width=" + window_width + ",height=20")
            ajax_helpers.command_functions.close()
            send_inputs('refresh_modal', function (form_response) {
                load_external_modal(doc, form_response)
            })
            //modal_container = get_modal_container();
            //modal_name = modal_container.find("input[name='modal_name']").val();
            //window.open('/modal/' + modal_name + '/', width=600, height=400 )
            //  modal_div().toggleClass('minimised')
            //   $('.modal-backdrop').toggle();
            //    $('body').removeClass('modal-open')
            //   modal_div().hide()
        }

        var form_change_functions = {
            hide: function (config) {
                $(config.selector).hide()
            },
            show: function (config) {
                $(config.selector).show()
            },
            disable: function (config) {
                $(config.selector).attr('disabled', true)
            },
            enable: function (config) {
                $(config.selector).attr('disabled', false)
            },
            clear: function (config) {
                $(config.selector + ' input').val('')
            },
            send_inputs: function (config, e) {
                if (e !== undefined) {
                    django_modal.send_inputs(config.button)
                }
            },
            html: function (config, e, value) {
                $(config.selector).html(value);
            }

        }

        var modal_triggers = {}

        function reset_triggers(form_id){
            var field;
            for (var f in django_modal.modal_triggers[form_id]){
                field = $('#' + form_id + ' [name="' + f + '"]')
                alter_form(field)
            }
        }

        function alter_form(field, e) {
            if (e !== undefined) {
                e.stopPropagation();
            }
            var value
            var element = $(field)
            var form_id = element.closest('form').attr('id')
            var config = django_modal.modal_triggers[form_id][element.attr('name')]

            if (element.length === 1) {
                switch (element.prop('type')) {
                    case 'checkbox':
                        if (element.is(':checked')) {
                            value = 'checked'
                        } else {
                            value = 'unchecked'
                        }
                        break;
                    default:
                        value = element.val()
                }
            } else if (element.length > 1) {
                for (var f = 0; f < element.length; f++) {
                    if ($(element[f]).prop('checked')) {
                        value = $(element[f]).val()
                        break
                    }
                }
            } else {
                value = null;
            }
            if (Array.isArray(config)) {
                for (var c of config) {
                    perform_function(c, value, e)
                }
            } else {
                perform_function(config, value, e)
            }
        }

        function perform_function(config, value, e) {
            var parameters;
            var html_function = config.values[value]

            if (html_function === undefined) {
                var default_config = config.default;

                if (default_config !== undefined) {
                    if (default_config instanceof Array) {
                        parameters = default_config[1]
                        default_config = default_config[0]
                    }
                    form_change_functions[default_config](config, e, parameters)
                }
            } else {
                if (html_function instanceof Array) {
                    parameters = html_function[1]
                    html_function = html_function[0]
                }
                form_change_functions[html_function](config, e, parameters)
            }
        }

        return {
            show_modal,
            send_inputs,
            minimise,
            create_modal,
            process_commands_lock,
            active_modal_container_id,
            modal_triggers,
            alter_form,
            form_change_functions,
            reset_triggers,
            modal_div,
            timeout,
        }
    }();
}
