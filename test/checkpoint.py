# 此处默认使用sqlite3作为checkpoint
import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver  # type: ignore[import-not-found]
import argparse


_checkpoint_conn = sqlite3.connect("data/langgraph_checkpoints.sqlite", check_same_thread=False)
checkpointer = SqliteSaver(_checkpoint_conn)
checkpointer.setup()


def show_all_threads():
    """
    展示所有目前保存的 thread_id
    input:
        None
    output:
        list[str]: list of all thread ids
    """
    history = checkpointer.list(None)
    history = list(history)
    thread_ids = [history_item.config['configurable']['thread_id'] for history_item in history]
    thread_ids = list(set(thread_ids))
    print(thread_ids)
    
    return thread_ids


def show_thread_history(thread_id: str):
    """
    通过制定的thread id展示对应的thread history
    input:
        thread_id: str
            指定的需要查询的thread id   
    output:
        None
    """
    # langgraph checkpointer.list() expects a config dict (or None),
    # not a raw thread_id string.
    config = {"configurable": {"thread_id": thread_id}}
    history_tuple = checkpointer.get_tuple(config)
    checkpoint_tuple = history_tuple.checkpoint
    chat_history = checkpoint_tuple['channel_values']['messages']
    for chat in chat_history:
        print("============")
        chat_type = type(chat).__name__
        chat_content = chat.content
        if chat_type == 'HumanMessage':
            print("HumanMessage: ")
            print("\t",chat_content)
        elif chat_type == 'AIMessage':
            print("AIMessage: ")
            # 这里需要处理tool_calls的情况
            if 'tool_calls' in chat.response_metadata['finish_reason']:
                for tool_call in chat.tool_calls:
                    print("\t calling tool: ", tool_call['name'])
            # 这里处理传统的AIMessage情况
            elif "stop" in chat.response_metadata['finish_reason']:
                print("\t AI Output: ")
                print("\t",chat_content)
        elif chat_type == 'ToolMessage':
            print("ToolMessage: ")
            print("\t",chat.content)






def delete_thread_history(thread_id: str):
    """
    通过制定的thread id删除对应的thread history
    input:
        thread_id: str
    output:
        bool: True if deleted successfully, False otherwise
    """
    try:
        checkpointer.delete_thread(thread_id)
        print(f"Thread {thread_id} deleted successfully")
        return True
    except Exception as e:
        print(f"Error deleting thread {thread_id}: {e}")
        return False








if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='LangGraph Checkpoint Tools')
    parser.add_argument('--display', default=True, action='store_true', help='Show all thread history')
    parser.add_argument('--delete', default=None, type=str, help='Delete a thread history by id')
    parser.add_argument('--show', default=None, type=str, help='look up for a thread history by id')
    args = parser.parse_args()

    if args.show:
        show_thread_history(args.show)
    elif args.delete:
        delete_thread_history(args.delete)
    elif args.display:
        show_all_threads()