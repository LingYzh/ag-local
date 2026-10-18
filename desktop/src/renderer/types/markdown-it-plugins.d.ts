declare module 'markdown-it-footnote' {
    import type MarkdownIt from 'markdown-it';

    function footnote(md: MarkdownIt): void;

    export default footnote;
}

declare module 'markdown-it-task-lists' {
    import type MarkdownIt from 'markdown-it';

    interface TaskListsOptions {
        enabled?: boolean;
        label?: boolean;
        labelAfter?: boolean;
    }

    function taskLists(md: MarkdownIt, options?: TaskListsOptions): void;

    export default taskLists;
}

declare module 'markdown-it-deflist' {
    import type MarkdownIt from 'markdown-it';

    function deflist(md: MarkdownIt): void;

    export default deflist;
}

declare module 'markdown-it-mark' {
    import type MarkdownIt from 'markdown-it';

    function mark(md: MarkdownIt): void;

    export default mark;
}

declare module 'markdown-it-sub' {
    import type MarkdownIt from 'markdown-it';

    function sub(md: MarkdownIt): void;

    export default sub;
}

declare module 'markdown-it-sup' {
    import type MarkdownIt from 'markdown-it';

    function sup(md: MarkdownIt): void;

    export default sup;
}
