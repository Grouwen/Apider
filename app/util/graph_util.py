from langgraph.types import interrupt


def hitl_is_continue(message:str)->bool:
    """
    给出提示，不要加选项
    :param message: 只给提示，不要加选项
    :return: 用户是否继续
    """
    info= {
        "message": message+"\n输入1确认",
    }

    user_input = interrupt(info)

    if user_input == "1":
        return True
    else:
        return False


def ask_user_input(question:str)->str:
    """
    向用户提问并暂停图，等用户回答后从 checkpoint 恢复
    :param question: 要问用户的问题
    :return: 用户的回答；用户没有输入内容时返回说明文本
    """
    info= {
        "message": "[Apider] Agent 需要你的回答才能继续：\n"+question,
    }

    user_input = interrupt(info)

    answer = str(user_input).strip()
    return answer or "（用户没有回答）"
